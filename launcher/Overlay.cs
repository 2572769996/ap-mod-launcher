// Performance overlay: FPS, CPU and GPU load and temperature in a small click-through window
// drawn over the game window, only while the game is the window in front.
//
// Nothing touches the game: its process id comes from the process list (only Process.Id is read)
// and its window from EnumWindows; no handle to the game process is opened and nothing is loaded
// into it. FPS counts the game's Present calls in a real-time ETW trace of the
// Microsoft-Windows-DXGI provider (as PresentMon does), which Windows allows only administrators
// and members of Performance Log Users (FpsPermission). CPU and GPU load and the CPU (ACPI thermal
// zone) temperature come from Windows performance counters (PDH), the GPU temperature from the
// display driver (D3DKMT). No driver and no administrator rights are needed for those.

using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Globalization;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Principal;
using System.Text;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Documents;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Threading;

namespace ApModding.Launcher {
    public sealed class PerformanceOverlay : IDisposable {
        const int Inset = 12;   // physical pixels inside the top-left corner of the game's client area
        readonly string processName;
        readonly EventHandler exitHandler;
        readonly UnhandledExceptionEventHandler crashHandler;
        Dispatcher dispatcher;
        Window window;
        IntPtr handle;
        OverlayPanel panel;
        DispatcherTimer timer;
        Sampling sampling;
        PresentCounter presents;
        bool started, disposed, fpsAllowed = true;

        public PerformanceOverlay(string processName) {
            if (String.IsNullOrEmpty(processName)) throw new ArgumentException("The game's process name is needed.", "processName");
            this.processName = processName.EndsWith(".exe", StringComparison.OrdinalIgnoreCase) ? processName.Substring(0, processName.Length - 4) : processName;
            exitHandler = (s, e) => StopTrace();
            crashHandler = (s, e) => StopTrace();
        }

        // False when Windows refused the FPS trace session (neither administrator nor Performance Log Users).
        public bool FpsAllowed { get { return fpsAllowed; } }

        // UI thread. Starts sampling; the overlay shows over the game window while that window is in front.
        public void Start() {
            if (started || disposed) return;
            started = true;
            try {
                dispatcher = Dispatcher.CurrentDispatcher;
                AppDomain.CurrentDomain.ProcessExit += exitHandler;
                AppDomain.CurrentDomain.UnhandledException += crashHandler;
                presents = new PresentCounter();
                presents.Start();
                fpsAllowed = presents.Allowed;
                sampling = new Sampling(processName, presents);
                panel = new OverlayPanel();
                window = CreateWindow(panel.Root);
                handle = new WindowInteropHelper(window).Handle;
                timer = new DispatcherTimer(DispatcherPriority.Normal, dispatcher) { Interval = TimeSpan.FromMilliseconds(250) };
                timer.Tick += (s, e) => Tick();
                timer.Start();
            } catch (Exception) { Stop(); throw; }   // e.g. not called on a WPF (STA) thread
        }

        // Hides the overlay, stops sampling and the trace session. Repeatable; from another thread the
        // trace stops at once and the window closes on the UI thread.
        public void Stop() {
            if (!started) return;
            if (dispatcher != null && !dispatcher.CheckAccess()) {
                StopTrace();
                try { dispatcher.BeginInvoke(new Action(Stop)); } catch (Exception) { }
                return;
            }
            started = false;
            if (timer != null) { timer.Stop(); timer = null; }
            if (sampling != null) { sampling.Stop(); sampling = null; }
            StopTrace();
            if (window != null) { try { window.Close(); } catch (Exception) { } window = null; }
            handle = IntPtr.Zero; panel = null;
            AppDomain.CurrentDomain.ProcessExit -= exitHandler;
            AppDomain.CurrentDomain.UnhandledException -= crashHandler;
        }

        public void Dispose() { disposed = true; Stop(); }

        void StopTrace() {
            var counter = presents;
            if (counter != null) counter.Stop();
        }

        // Every 250 ms: find the game window, show the overlay on it only while it is in front.
        void Tick() {
            if (!started || window == null) return;
            try {
                int[] pids = sampling.Pids;
                int pid;
                IntPtr game = FindGameWindow(pids, out pid);
                if (game == IntPtr.Zero) pid = Array.IndexOf(pids, presents.Target) >= 0 ? presents.Target : (pids.Length > 0 ? pids[0] : 0);
                presents.Target = pid;
                OverlayNative.POINT origin;
                if (game != IntPtr.Zero && OverlayNative.GetForegroundWindow() == game && !OverlayNative.IsIconic(game) && ClientOrigin(game, out origin)) {
                    panel.Update(sampling.Latest, fpsAllowed);
                    Place(origin);
                    if (!window.IsVisible) { window.Show(); Place(origin); }
                } else if (window.IsVisible) window.Hide();
            } catch (Exception) { }   // a failed check leaves the overlay as it is until the next one
        }

        void Place(OverlayNative.POINT origin) {   // physical pixels, so the DPI does not matter; re-asserts topmost
            OverlayNative.SetWindowPos(handle, OverlayNative.HwndTopmost, origin.X + Inset, origin.Y + Inset, 0, 0, OverlayNative.SwpNoSize | OverlayNative.SwpNoActivate);
        }

        static bool ClientOrigin(IntPtr window, out OverlayNative.POINT origin) {
            origin = new OverlayNative.POINT();
            OverlayNative.RECT client;
            return OverlayNative.GetClientRect(window, out client) && client.Right > 0 && client.Bottom > 0 && OverlayNative.ClientToScreen(window, ref origin);
        }

        // The largest visible top-level window of these processes, found without a handle to them.
        static IntPtr FindGameWindow(int[] pids, out int pid) {
            IntPtr best = IntPtr.Zero;
            long bestArea = 0;
            int bestPid = 0;
            if (pids.Length > 0)
                OverlayNative.EnumWindows((window, parameter) => {
                    uint owner;
                    OverlayNative.GetWindowThreadProcessId(window, out owner);
                    OverlayNative.RECT rect;
                    if (Array.IndexOf(pids, (int)owner) >= 0 && OverlayNative.IsWindowVisible(window) && OverlayNative.GetWindowRect(window, out rect)) {
                        long area = (long)(rect.Right - rect.Left) * (rect.Bottom - rect.Top);
                        if (area > bestArea) { best = window; bestArea = area; bestPid = (int)owner; }
                    }
                    return true;
                }, IntPtr.Zero);
            pid = bestPid;
            return best;
        }

        static Window CreateWindow(UIElement content) {
            var overlay = new Window {
                WindowStyle = WindowStyle.None, AllowsTransparency = true, Background = Brushes.Transparent, Topmost = true,
                ShowInTaskbar = false, ShowActivated = false, Focusable = false, SizeToContent = SizeToContent.WidthAndHeight,
                ResizeMode = ResizeMode.NoResize, IsHitTestVisible = false, Title = "AP performance overlay", Content = content
            };
            try {   // WPF makes the first window of an application its main window; never this one
                var application = Application.Current;
                if (application != null && application.MainWindow == overlay) application.MainWindow = null;
            } catch (Exception) { }
            overlay.SourceInitialized += (s, e) => {   // click-through, no activation, not in Alt+Tab
                IntPtr own = new WindowInteropHelper((Window)s).Handle;
                int style = OverlayNative.GetWindowLong(own, OverlayNative.GwlExStyle);
                OverlayNative.SetWindowLong(own, OverlayNative.GwlExStyle, style | OverlayNative.WsExTransparent | OverlayNative.WsExLayered | OverlayNative.WsExToolWindow | OverlayNative.WsExNoActivate);
            };
            new WindowInteropHelper(overlay).EnsureHandle();   // the styles are set before it is first shown
            return overlay;
        }

        static int[] ProcessIds(string name) {   // only Process.Id: no handle to the process is opened
            try {
                Process[] found = Process.GetProcessesByName(name);
                var ids = new int[found.Length];
                for (int i = 0; i < found.Length; i++) { ids[i] = found[i].Id; found[i].Dispose(); }
                return ids;
            } catch (Exception) { return new int[0]; }
        }

        // One Start..Stop: reads the sensors every 500 ms on a background thread, the process ids every 2 s.
        sealed class Sampling {
            readonly string processName;
            readonly PresentCounter presents;
            readonly object gate = new object();
            bool stopping;
            volatile OverlayReading latest = new OverlayReading();
            volatile int[] pids = new int[0];

            public Sampling(string processName, PresentCounter presents) {
                this.processName = processName;
                this.presents = presents;
                new Thread(Loop) { IsBackground = true, Name = "Performance overlay sampler" }.Start();
            }

            public OverlayReading Latest { get { return latest; } }
            public int[] Pids { get { return pids; } }
            public void Stop() { lock (gate) { stopping = true; Monitor.PulseAll(gate); } }

            void Loop() {
                var sensors = new PerformanceSensors();
                try {
                    var clock = Stopwatch.StartNew();
                    for (int tick = 0; ; tick++) {
                        long begun = clock.ElapsedMilliseconds;
                        if (tick % 4 == 0) pids = ProcessIds(processName);
                        var reading = sensors.Read();
                        reading.Fps = presents.Fps();
                        latest = reading;
                        int wait = (int)Math.Max(50, 500 - (clock.ElapsedMilliseconds - begun));
                        lock (gate) {
                            if (!stopping) Monitor.Wait(gate, wait);
                            if (stopping) break;
                        }
                    }
                } catch (Exception) { }
                finally { sensors.Dispose(); }
            }
        }
    }

    // FPS needs a trace session, which Windows allows administrators and the built-in Performance
    // Log Users group (S-1-5-32-559). Joining the group takes effect at the next sign-in.
    public static class FpsPermission {
        const string PerformanceLogUsers = "S-1-5-32-559";
        const int ErrorMemberInAlias = 1378, ErrorInvalidParameter = 87;

        // An elevated administrator, or a member of Performance Log Users in this sign-in.
        public static bool HasPermission() {
            try {
                using (var identity = WindowsIdentity.GetCurrent()) {
                    if (new WindowsPrincipal(identity).IsInRole(WindowsBuiltInRole.Administrator)) return true;
                    foreach (var group in identity.Groups) if (group.Value == PerformanceLogUsers) return true;
                }
            } catch (Exception) { }
            return false;
        }

        // Only in the elevated "--allow-fps <user SID>" process: adds that user to Performance Log Users.
        // 0 when done (or already a member), else the Windows error code.
        public static int Grant(string userSid) {
            try {
                var user = new SecurityIdentifier(userSid);
                string group;
                int error = GroupName(out group);
                if (error != 0) return error;
                var sid = new byte[user.BinaryLength];
                user.GetBinaryForm(sid, 0);
                IntPtr copy = Marshal.AllocHGlobal(sid.Length), member = Marshal.AllocHGlobal(IntPtr.Size);
                try {
                    Marshal.Copy(sid, 0, copy, sid.Length);
                    Marshal.WriteIntPtr(member, copy);   // LOCALGROUP_MEMBERS_INFO_0 { PSID lgrmi0_sid }
                    int result = OverlayNative.NetLocalGroupAddMembers(null, group, 0, member, 1);
                    return result == ErrorMemberInAlias ? 0 : result;
                } finally { Marshal.FreeHGlobal(member); Marshal.FreeHGlobal(copy); }
            } catch (ArgumentException) { return ErrorInvalidParameter; }   // not a SID
            catch (Exception failure) { return failure.HResult != 0 ? failure.HResult : ErrorInvalidParameter; }
        }

        // The group's name in the Windows language (the API wants the name, which is translated).
        internal static int GroupName(out string name) {
            name = null;
            var group = new SecurityIdentifier(PerformanceLogUsers);
            var sid = new byte[group.BinaryLength];
            group.GetBinaryForm(sid, 0);
            var account = new StringBuilder(256);
            var domain = new StringBuilder(256);
            uint accountLength = (uint)account.Capacity, domainLength = (uint)domain.Capacity;
            int use;
            if (!OverlayNative.LookupAccountSidW(null, sid, account, ref accountLength, domain, ref domainLength, out use)) return Marshal.GetLastWin32Error();
            name = account.ToString();
            return 0;
        }

        // Starts this program elevated with --allow-fps <current user SID> and waits for it.
        // False when that failed or the UAC prompt was cancelled (Win32Exception 1223).
        public static bool RequestGrant() {
            try {
                string user;
                using (var identity = WindowsIdentity.GetCurrent()) user = identity.User.Value;
                var entry = Assembly.GetEntryAssembly();
                string program = entry != null ? entry.Location : Process.GetCurrentProcess().MainModule.FileName;
                var info = new ProcessStartInfo(program, "--allow-fps " + user) { UseShellExecute = true, Verb = "runas" };
                using (var process = Process.Start(info)) {
                    if (process == null) return false;
                    process.WaitForExit();
                    return process.ExitCode == 0;
                }
            } catch (Win32Exception) { return false; }
            catch (Exception) { return false; }
        }
    }

    sealed class OverlayReading {   // NaN: not available, shown as a dash
        public double Fps = Double.NaN, Cpu = Double.NaN, CpuTemperature = Double.NaN, Gpu = Double.NaN, GpuTemperature = Double.NaN;
    }

    // The overlay's content, one line with gold labels: "FPS 60  ·  CPU 23% 61°C  ·  GPU 87% 72°C".
    sealed class OverlayPanel {
        public const string Dash = "\u2013";   // en dash
        public readonly Border Root;
        readonly Run fps = new Run(), cpu = new Run(), gpu = new Run();

        public OverlayPanel() {
            var text = new TextBlock { FontFamily = new FontFamily("Segoe UI"), FontWeight = FontWeights.SemiBold, FontSize = 13, Foreground = Paint("#F7F3EB") };
            TextOptions.SetTextFormattingMode(text, TextFormattingMode.Display);
            Brush gold = Paint("#E2CE9F");
            text.Inlines.Add(new Run("FPS") { Foreground = gold }); text.Inlines.Add(fps);
            text.Inlines.Add(new Run("  \u00B7  "));   // middle dot
            text.Inlines.Add(new Run("CPU") { Foreground = gold }); text.Inlines.Add(cpu);
            text.Inlines.Add(new Run("  \u00B7  "));
            text.Inlines.Add(new Run("GPU") { Foreground = gold }); text.Inlines.Add(gpu);
            Root = new Border {
                Background = Paint("#CC101925"), BorderBrush = Paint("#607687"), BorderThickness = new Thickness(1), CornerRadius = new CornerRadius(6),
                Padding = new Thickness(8, 4, 8, 4), UseLayoutRounding = true, SnapsToDevicePixels = true, Child = text
            };
            Update(new OverlayReading(), true);
        }

        public void Update(OverlayReading reading, bool fpsAllowed) {
            Set(fps, " " + (fpsAllowed ? Whole(reading.Fps, "") : Dash));
            Set(cpu, Pair(reading.Cpu, reading.CpuTemperature));
            Set(gpu, Pair(reading.Gpu, reading.GpuTemperature));
        }

        static string Pair(double load, double temperature) {
            if (Double.IsNaN(load) && Double.IsNaN(temperature)) return " " + Dash;
            return " " + Whole(load, "%") + " " + Whole(temperature, "\u00B0C");
        }
        static string Whole(double value, string unit) {
            if (Double.IsNaN(value) || Double.IsInfinity(value)) return Dash;
            return Math.Round(value, MidpointRounding.AwayFromZero).ToString("0", CultureInfo.InvariantCulture) + unit;
        }
        static void Set(Run run, string text) { if (run.Text != text) run.Text = text; }
        static Brush Paint(string colour) {
            var brush = new SolidColorBrush((Color)ColorConverter.ConvertFromString(colour));
            brush.Freeze();
            return brush;
        }
    }

    // CPU and GPU load and temperature. Used by one thread at a time (the sampler).
    sealed class PerformanceSensors : IDisposable {
        readonly PdhCounter engines = new PdhCounter(@"\GPU Engine(*)\Utilization Percentage");
        readonly PdhCounter zones = new PdhCounter(@"\Thermal Zone Information(*)\High Precision Temperature");
        long idle, kernel, user;

        public OverlayReading Read() {   // each value on its own: one failing leaves the others
            var reading = new OverlayReading();
            try { reading.Cpu = CpuPercent(); } catch (Exception) { }
            try { reading.Gpu = GpuPercent(); } catch (Exception) { }
            try { reading.CpuTemperature = CpuTemperature(); } catch (Exception) { }
            try { reading.GpuTemperature = GpuTemperature(); } catch (Exception) { }
            return reading;
        }

        // All processors since the last call (GetSystemTimes; the kernel time includes the idle time).
        public double CpuPercent() {
            long nowIdle, nowKernel, nowUser;
            if (!OverlayNative.GetSystemTimes(out nowIdle, out nowKernel, out nowUser)) return Double.NaN;
            bool first = kernel == 0;
            long total = (nowKernel - kernel) + (nowUser - user), rest = nowIdle - idle;
            idle = nowIdle; kernel = nowKernel; user = nowUser;
            if (first || total <= 0) return Double.NaN;
            return Clamp(100.0 * (total - rest) / total);
        }

        // As Task Manager shows it: each engine's utilization summed over the processes, the busiest engine.
        public double GpuPercent() {
            var values = engines.Read();
            if (values == null) return Double.NaN;
            var sums = new Dictionary<string, double>(StringComparer.Ordinal);
            foreach (var pair in values) {
                // pid_1234_luid_0x00000000_0x0000D1B5_phys_0_eng_0_engtype_3D -> luid_0x00000000_0x0000D1B5_phys_0_eng_0
                int start = pair.Key.IndexOf("luid_", StringComparison.Ordinal);
                if (start < 0) continue;
                int end = pair.Key.IndexOf("_engtype", start, StringComparison.Ordinal);
                string engine = end > start ? pair.Key.Substring(start, end - start) : pair.Key.Substring(start);
                double sum;
                sums.TryGetValue(engine, out sum);
                sums[engine] = sum + pair.Value;
            }
            if (sums.Count == 0) return Double.NaN;
            double busiest = 0;
            foreach (double engineTotal in sums.Values) busiest = Math.Max(busiest, engineTotal);
            return Clamp(busiest);
        }

        // The warmest ACPI thermal zone, in tenths of a kelvin: the only CPU temperature Windows offers without a driver.
        public double CpuTemperature() {
            var values = zones.Read();
            if (values == null) return Double.NaN;
            double warmest = Double.NaN;
            foreach (var pair in values) {
                double celsius = pair.Value / 10.0 - 273.15;
                if (celsius >= 1 && celsius <= 125 && (Double.IsNaN(warmest) || celsius > warmest)) warmest = celsius;
            }
            return warmest;
        }

        // The warmest display adapter, from the driver's performance data (D3DKMT, deci-degrees Celsius).
        public static double GpuTemperature() {
            IntPtr enumeration = OverlayNative.Zeroed(16), perf = OverlayNative.Zeroed(64), query = OverlayNative.Zeroed(24), adapters = IntPtr.Zero;
            try {
                // D3DKMT_ENUMADAPTERS2 { ULONG NumAdapters; D3DKMT_ADAPTERINFO* pAdapters @8 }: the count first, then the
                // adapters (the count can be well above the adapters then returned: 34 for 2 on the test PC)
                if (OverlayNative.D3DKMTEnumAdapters2(enumeration) != 0) return Double.NaN;
                int count = Marshal.ReadInt32(enumeration, 0);
                if (count <= 0 || count > 1024) return Double.NaN;
                adapters = OverlayNative.Zeroed(count * 20);   // D3DKMT_ADAPTERINFO: hAdapter, LUID, NumOfSources, BOOL
                Marshal.WriteIntPtr(enumeration, 8, adapters);
                if (OverlayNative.D3DKMTEnumAdapters2(enumeration) != 0) return Double.NaN;
                count = Math.Min(count, Marshal.ReadInt32(enumeration, 0));
                double warmest = Double.NaN;
                for (int i = 0; i < count; i++) {
                    uint adapter = (uint)Marshal.ReadInt32(adapters, i * 20);
                    try {
                        Marshal.Copy(new byte[64], 0, perf, 64);   // D3DKMT_ADAPTER_PERFDATA, PhysicalAdapterIndex 0
                        Marshal.WriteInt32(query, 0, (int)adapter);   // D3DKMT_QUERYADAPTERINFO
                        Marshal.WriteInt32(query, 4, 62);             // KMTQAITYPE_ADAPTERPERFDATA
                        Marshal.WriteIntPtr(query, 8, perf);
                        Marshal.WriteInt32(query, 16, 64);
                        if (OverlayNative.D3DKMTQueryAdapterInfo(query) != 0) continue;
                        int temperature = Marshal.ReadInt32(perf, 56);
                        if (temperature > 0 && temperature < 1500 && (Double.IsNaN(warmest) || temperature / 10.0 > warmest)) warmest = temperature / 10.0;
                    } finally { OverlayNative.D3DKMTCloseAdapter(ref adapter); }
                }
                return warmest;
            } finally {
                Marshal.FreeHGlobal(enumeration); Marshal.FreeHGlobal(perf); Marshal.FreeHGlobal(query);
                if (adapters != IntPtr.Zero) Marshal.FreeHGlobal(adapters);
            }
        }

        static double Clamp(double percent) { return Math.Max(0, Math.Min(100, percent)); }

        public void Dispose() { engines.Dispose(); zones.Dispose(); }
    }

    // One wildcard performance counter in its own PDH query, by its English path (works in any Windows language).
    sealed class PdhCounter : IDisposable {
        const uint Format = 0x00000200 | 0x00008000;   // PDH_FMT_DOUBLE | PDH_FMT_NOCAP100
        const uint MoreData = 0x800007D2;              // PDH_MORE_DATA
        const int ItemSize = 24;                       // PDH_FMT_COUNTERVALUE_ITEM_W (x64): szName, CStatus @8, double @16
        readonly string path;
        IntPtr query, counter;
        DateTime retry;

        public PdhCounter(string path) { this.path = path; }

        // Collects now; every instance's value, or null (not available, or the first sample of a rate counter).
        public List<KeyValuePair<string, double>> Read() {
            if (query == IntPtr.Zero && !Open()) return null;
            if (OverlayNative.PdhCollectQueryData(query) != 0) return null;
            uint size = 0, count;
            if (OverlayNative.PdhGetFormattedCounterArrayW(counter, Format, ref size, out count, IntPtr.Zero) != MoreData || size == 0) return null;
            IntPtr items = Marshal.AllocHGlobal((int)size);
            try {
                if (OverlayNative.PdhGetFormattedCounterArrayW(counter, Format, ref size, out count, items) != 0) return null;
                var values = new List<KeyValuePair<string, double>>((int)count);
                for (int i = 0; i < count; i++) {
                    IntPtr item = items + i * ItemSize;
                    int status = Marshal.ReadInt32(item, 8);
                    if (status != 0 && status != 1) continue;   // PDH_CSTATUS_VALID_DATA, PDH_CSTATUS_NEW_DATA
                    values.Add(new KeyValuePair<string, double>(Marshal.PtrToStringUni(Marshal.ReadIntPtr(item, 0)), BitConverter.Int64BitsToDouble(Marshal.ReadInt64(item, 16))));
                }
                return values;
            } finally { Marshal.FreeHGlobal(items); }
        }

        bool Open() {
            if (DateTime.UtcNow < retry) return false;
            retry = DateTime.UtcNow.AddSeconds(10);
            IntPtr newQuery, newCounter;
            if (OverlayNative.PdhOpenQueryW(null, IntPtr.Zero, out newQuery) != 0) return false;
            if (OverlayNative.PdhAddEnglishCounterW(newQuery, path, IntPtr.Zero, out newCounter) != 0) { OverlayNative.PdhCloseQuery(newQuery); return false; }
            query = newQuery; counter = newCounter;
            return true;
        }

        public void Dispose() {
            if (query != IntPtr.Zero) OverlayNative.PdhCloseQuery(query);
            query = counter = IntPtr.Zero;
        }
    }

    // Counts the game's DXGI Present calls (Present_Start, event 42) in a real-time ETW session.
    sealed class PresentCounter {
        public const string SessionName = "APModLauncherFPS";
        const int PropertiesSize = 120, NameBytes = 2048;   // EVENT_TRACE_PROPERTIES (x64), then room for the session name
        const int LogFileSize = 448;                        // EVENT_TRACE_LOGFILEW (x64)
        const uint ErrorAccessDenied = 5, ErrorAlreadyExists = 183, ControlStop = 1;
        const long InvalidTrace = -1;                       // INVALID_PROCESSTRACE_HANDLE
        static readonly Guid DxgiProvider = new Guid("CA11C036-0102-4A2D-A6AD-F03CFED5D3C9");   // Microsoft-Windows-DXGI
        static readonly long DxgiLow = BitConverter.ToInt64(DxgiProvider.ToByteArray(), 0), DxgiHigh = BitConverter.ToInt64(DxgiProvider.ToByteArray(), 8);
        static readonly long Second = Stopwatch.Frequency;   // the time stamps stay QPC ticks (raw time stamps)

        readonly object control = new object(), gate = new object();
        readonly OverlayNative.EventRecordCallback callback;   // in a field: alive while ProcessTrace calls it
        readonly Queue<long> stamps = new Queue<long>();       // the game's Present_Start time stamps, last 2 s
        long session, trace = InvalidTrace, newest, arrived;
        bool running;
        volatile int target;
        volatile bool allowed = true;
        uint error;

        public PresentCounter() { callback = OnEvent; }

        public bool Allowed { get { return allowed; } }   // false: Windows refused the session (access denied)
        public uint Error { get { return error; } }        // the last Windows error of Start

        // The game's process id (0: none). Changing it forgets the presents counted so far.
        public int Target {
            get { return target; }
            set { if (value == target) return; lock (gate) { target = value; stamps.Clear(); newest = 0; arrived = 0; } }
        }

        // Starts the session and its consumer thread; false without FPS. Never throws.
        public bool Start() {
            lock (control) {
                if (running) return true;
                try {
                    error = StartSession();
                    if (error == ErrorAlreadyExists) { Control(0, SessionName); error = StartSession(); }   // left behind by a crash
                    if (error != 0) { if (error == ErrorAccessDenied) allowed = false; return false; }
                    running = true;
                    Guid provider = DxgiProvider;
                    error = OverlayNative.EnableTraceEx2(session, ref provider, 1, 4, 0, 0, 0, IntPtr.Zero);   // ENABLE_PROVIDER, TRACE_LEVEL_INFORMATION
                    if (error == 0) trace = Open();
                    if (error != 0 || trace == InvalidTrace) {
                        if (error == ErrorAccessDenied) allowed = false;
                        StopLocked();
                        return false;
                    }
                    long opened = trace;
                    new Thread(() => Consume(opened)) { IsBackground = true, Name = "Performance overlay FPS trace" }.Start();
                    return true;
                } catch (Exception) {
                    try { StopLocked(); } catch (Exception) { }
                    return false;
                }
            }
        }

        // Stops the session (which ends ProcessTrace) and closes the consumer. Any thread, repeatable.
        public void Stop() {
            lock (control) { try { StopLocked(); } catch (Exception) { } }
        }

        void StopLocked() {
            if (running) { running = false; Control(session, null); }
            if (trace != InvalidTrace) { OverlayNative.CloseTrace(trace); trace = InvalidTrace; }
        }

        // Presents in the second up to the newest one; NaN when none arrived for 2 seconds.
        public double Fps() {
            lock (gate) {
                if (stamps.Count == 0 || Stopwatch.GetTimestamp() - arrived > 2 * Second) return Double.NaN;
                int count = 0;
                foreach (long stamp in stamps) if (stamp > newest - Second) count++;
                return count;
            }
        }

        uint StartSession() {
            IntPtr properties = Properties();
            try {
                long started;
                uint result = OverlayNative.StartTraceW(out started, SessionName, properties);
                if (result == 0) session = started;
                return result;
            } finally { Marshal.FreeHGlobal(properties); }
        }

        static uint Control(long sessionHandle, string name) {   // EVENT_TRACE_CONTROL_STOP, by handle or by name
            IntPtr properties = Properties();
            try { return OverlayNative.ControlTraceW(sessionHandle, name, properties, ControlStop); }
            finally { Marshal.FreeHGlobal(properties); }
        }

        // EVENT_TRACE_PROPERTIES (x64) and the session name: real time, QPC time stamps.
        static IntPtr Properties() {
            int size = PropertiesSize + NameBytes;
            IntPtr properties = OverlayNative.Zeroed(size);
            Marshal.WriteInt32(properties, 0, size);              // Wnode.BufferSize
            Marshal.WriteInt32(properties, 40, 1);                // Wnode.ClientContext: QueryPerformanceCounter
            Marshal.WriteInt32(properties, 44, 0x00020000);       // Wnode.Flags: WNODE_FLAG_TRACED_GUID
            Marshal.WriteInt32(properties, 64, 0x100);            // LogFileMode: EVENT_TRACE_REAL_TIME_MODE
            Marshal.WriteInt32(properties, 68, 1);                // FlushTimer: deliver at least every second
            Marshal.WriteInt32(properties, 116, PropertiesSize);  // LoggerNameOffset
            Marshal.Copy(SessionName.ToCharArray(), 0, properties + PropertiesSize, SessionName.Length);
            return properties;
        }

        long Open() {
            IntPtr logfile = OverlayNative.Zeroed(LogFileSize), name = Marshal.StringToHGlobalUni(SessionName);
            try {
                Marshal.WriteIntPtr(logfile, 8, name);                          // LoggerName
                Marshal.WriteInt32(logfile, 28, 0x100 | 0x1000 | 0x10000000);   // ProcessTraceMode: REAL_TIME | RAW_TIMESTAMP (QPC, not FILETIME) | EVENT_RECORD
                Marshal.WriteIntPtr(logfile, 424, Marshal.GetFunctionPointerForDelegate(callback));   // EventRecordCallback
                long opened = OverlayNative.OpenTraceW(logfile);
                if (opened == InvalidTrace) error = (uint)Marshal.GetLastWin32Error();
                return opened;
            } finally { Marshal.FreeHGlobal(logfile); Marshal.FreeHGlobal(name); }
        }

        void Consume(long opened) {
            try { OverlayNative.ProcessTrace(new[] { opened }, 1, IntPtr.Zero, IntPtr.Zero); } catch (Exception) { }   // until the session stops
            GC.KeepAlive(callback);
        }

        // On the trace thread, for every event. EVENT_RECORD (x64): EventHeader.ProcessId @12,
        // TimeStamp @16, ProviderId @24, EventDescriptor.Id @40.
        void OnEvent(IntPtr record) {
            try {
                if (Marshal.ReadInt16(record, 40) != 42 || Marshal.ReadInt64(record, 24) != DxgiLow || Marshal.ReadInt64(record, 32) != DxgiHigh) return;
                int pid = Marshal.ReadInt32(record, 12);
                if (pid == 0 || pid != target) return;
                long stamp = Marshal.ReadInt64(record, 16);
                lock (gate) {
                    if (pid != target) return;
                    if (stamp > newest) newest = stamp;
                    stamps.Enqueue(stamp);
                    while (stamps.Count > 0 && (stamps.Peek() < newest - 2 * Second || stamps.Count > 4096)) stamps.Dequeue();
                    arrived = Stopwatch.GetTimestamp();
                }
            } catch (Exception) { }   // nothing may reach the native caller
        }
    }

    static class OverlayNative {
        public const int GwlExStyle = -20, WsExTransparent = 0x20, WsExToolWindow = 0x80, WsExLayered = 0x80000, WsExNoActivate = 0x8000000;
        public const uint SwpNoSize = 0x1, SwpNoActivate = 0x10;
        public static readonly IntPtr HwndTopmost = new IntPtr(-1);

        [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
        [StructLayout(LayoutKind.Sequential)] public struct POINT { public int X, Y; }
        public delegate bool EnumWindowsProc(IntPtr window, IntPtr parameter);
        [UnmanagedFunctionPointer(CallingConvention.Winapi)] public delegate void EventRecordCallback(IntPtr record);

        public static IntPtr Zeroed(int size) {
            IntPtr memory = Marshal.AllocHGlobal(size);
            Marshal.Copy(new byte[size], 0, memory, size);
            return memory;
        }

        [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc callback, IntPtr parameter);
        [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr window, out uint processId);
        [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr window);
        [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr window);
        [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
        [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr window, out RECT rect);
        [DllImport("user32.dll")] public static extern bool GetClientRect(IntPtr window, out RECT rect);
        [DllImport("user32.dll")] public static extern bool ClientToScreen(IntPtr window, ref POINT point);
        [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr window, IntPtr insertAfter, int x, int y, int width, int height, uint flags);
        [DllImport("user32.dll", EntryPoint = "GetWindowLongW")] public static extern int GetWindowLong(IntPtr window, int index);
        [DllImport("user32.dll", EntryPoint = "SetWindowLongW")] public static extern int SetWindowLong(IntPtr window, int index, int value);

        [DllImport("kernel32.dll")] public static extern bool GetSystemTimes(out long idle, out long kernel, out long user);

        [DllImport("pdh.dll", CharSet = CharSet.Unicode)] public static extern uint PdhOpenQueryW(string dataSource, IntPtr userData, out IntPtr query);
        [DllImport("pdh.dll", CharSet = CharSet.Unicode)] public static extern uint PdhAddEnglishCounterW(IntPtr query, string path, IntPtr userData, out IntPtr counter);
        [DllImport("pdh.dll")] public static extern uint PdhCollectQueryData(IntPtr query);
        [DllImport("pdh.dll", CharSet = CharSet.Unicode)] public static extern uint PdhGetFormattedCounterArrayW(IntPtr counter, uint format, ref uint bufferSize, out uint itemCount, IntPtr items);
        [DllImport("pdh.dll")] public static extern uint PdhCloseQuery(IntPtr query);

        [DllImport("gdi32.dll")] public static extern int D3DKMTEnumAdapters2(IntPtr enumAdapters);
        [DllImport("gdi32.dll")] public static extern int D3DKMTQueryAdapterInfo(IntPtr queryAdapterInfo);
        [DllImport("gdi32.dll")] public static extern int D3DKMTCloseAdapter(ref uint adapter);   // D3DKMT_CLOSEADAPTER { hAdapter }

        [DllImport("advapi32.dll", CharSet = CharSet.Unicode)] public static extern uint StartTraceW(out long session, string name, IntPtr properties);
        [DllImport("advapi32.dll", CharSet = CharSet.Unicode)] public static extern uint ControlTraceW(long session, string name, IntPtr properties, uint control);
        [DllImport("advapi32.dll")] public static extern uint EnableTraceEx2(long session, ref Guid provider, uint control, byte level, ulong matchAnyKeyword, ulong matchAllKeyword, uint timeout, IntPtr parameters);
        [DllImport("advapi32.dll", SetLastError = true)] public static extern long OpenTraceW(IntPtr logfile);
        [DllImport("advapi32.dll")] public static extern uint ProcessTrace(long[] handles, uint count, IntPtr startTime, IntPtr endTime);
        [DllImport("advapi32.dll")] public static extern uint CloseTrace(long trace);

        [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        public static extern bool LookupAccountSidW(string systemName, byte[] sid, StringBuilder name, ref uint nameLength, StringBuilder domain, ref uint domainLength, out int use);
        [DllImport("netapi32.dll", CharSet = CharSet.Unicode)] public static extern int NetLocalGroupAddMembers(string server, string group, int level, IntPtr members, int count);
    }
}
