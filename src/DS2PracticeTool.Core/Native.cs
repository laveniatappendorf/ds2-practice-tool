using System.Runtime.InteropServices;

namespace DS2PracticeTool.Core;

/// <summary>Win32 calls used by the tool (kernel32, user32, iphlpapi).</summary>
internal static class Native
{
    public const uint PROCESS_VM_OPERATION = 0x8, PROCESS_VM_READ = 0x10, PROCESS_VM_WRITE = 0x20,
        PROCESS_QUERY_INFORMATION = 0x400, PROCESS_QUERY_LIMITED_INFORMATION = 0x1000;
    public const uint THREAD_SUSPEND_RESUME = 0x2, THREAD_GET_CONTEXT = 0x8, THREAD_QUERY_INFORMATION = 0x40;
    public const uint MEM_COMMIT = 0x1000, MEM_RESERVE = 0x2000, MEM_FREE = 0x10000, MEM_RELEASE = 0x8000;
    public const uint PAGE_EXECUTE_READWRITE = 0x40, PAGE_READWRITE = 0x04;
    public const uint TH32CS_SNAPTHREAD = 0x4;
    public const uint STILL_ACTIVE = 259;

    [StructLayout(LayoutKind.Sequential)]
    public struct MEMORY_BASIC_INFORMATION
    {
        public ulong BaseAddress, AllocationBase;
        public uint AllocationProtect;
        public ushort PartitionId;
        public ulong RegionSize;
        public uint State, Protect, Type;
    }

    [StructLayout(LayoutKind.Sequential)]
    public struct THREADENTRY32
    {
        public uint dwSize, cntUsage, th32ThreadID, th32OwnerProcessID;
        public int tpBasePri, tpDeltaPri;
        public uint dwFlags;
    }

    [DllImport("kernel32", SetLastError = true)]
    public static extern IntPtr OpenProcess(uint access, bool inherit, int pid);

    [DllImport("kernel32", SetLastError = true)]
    public static extern bool CloseHandle(IntPtr h);

    [DllImport("kernel32", SetLastError = true)]
    public static extern bool ReadProcessMemory(IntPtr h, IntPtr addr, byte[] buf, nint size, out nint done);

    [DllImport("kernel32", SetLastError = true)]
    public static extern bool WriteProcessMemory(IntPtr h, IntPtr addr, byte[] buf, nint size, out nint done);

    [DllImport("kernel32", SetLastError = true)]
    public static extern nint VirtualQueryEx(IntPtr h, IntPtr addr, out MEMORY_BASIC_INFORMATION mbi, nint len);

    [DllImport("kernel32", SetLastError = true)]
    public static extern IntPtr VirtualAllocEx(IntPtr h, IntPtr addr, nint size, uint type, uint protect);

    [DllImport("kernel32", SetLastError = true)]
    public static extern bool VirtualProtectEx(IntPtr h, IntPtr addr, nint size, uint protect, out uint old);

    [DllImport("kernel32", SetLastError = true)]
    public static extern bool FlushInstructionCache(IntPtr h, IntPtr addr, nint size);

    [DllImport("kernel32", SetLastError = true)]
    public static extern bool GetExitCodeProcess(IntPtr h, out uint code);

    [DllImport("kernel32", SetLastError = true)]
    public static extern IntPtr CreateToolhelp32Snapshot(uint flags, int pid);

    [DllImport("kernel32", SetLastError = true)]
    public static extern bool Thread32First(IntPtr snap, ref THREADENTRY32 e);

    [DllImport("kernel32", SetLastError = true)]
    public static extern bool Thread32Next(IntPtr snap, ref THREADENTRY32 e);

    [DllImport("kernel32", SetLastError = true)]
    public static extern IntPtr OpenThread(uint access, bool inherit, uint tid);

    [DllImport("kernel32", SetLastError = true)]
    public static extern uint SuspendThread(IntPtr h);

    [DllImport("kernel32", SetLastError = true)]
    public static extern uint ResumeThread(IntPtr h);

    [DllImport("kernel32", SetLastError = true)]
    public static extern bool GetThreadContext(IntPtr h, IntPtr ctx);

    // loading the view DLL (CreateRemoteThread on LoadLibraryW)
    public const uint PROCESS_CREATE_THREAD = 0x2;
    public const uint WAIT_OBJECT_0 = 0;

    [DllImport("kernel32", SetLastError = true)]
    public static extern bool VirtualFreeEx(IntPtr h, IntPtr addr, nint size, uint type);

    [DllImport("kernel32", SetLastError = true)]
    public static extern IntPtr CreateRemoteThread(IntPtr h, IntPtr attrs, nint stack, IntPtr start, IntPtr param, uint flags, out uint tid);

    [DllImport("kernel32", SetLastError = true)]
    public static extern uint WaitForSingleObject(IntPtr h, uint ms);

    [DllImport("kernel32", SetLastError = true)]
    public static extern bool GetExitCodeThread(IntPtr h, out uint code);

    [DllImport("kernel32", SetLastError = true, CharSet = CharSet.Unicode)]
    public static extern IntPtr GetModuleHandleW(string name);

    [DllImport("kernel32", SetLastError = true, CharSet = CharSet.Ansi, BestFitMapping = false)]
    public static extern IntPtr GetProcAddress(IntPtr module, string name);

    [DllImport("user32")]
    public static extern short GetAsyncKeyState(int vk);

    [DllImport("user32")]
    public static extern IntPtr GetForegroundWindow();

    [DllImport("user32")]
    public static extern uint GetWindowThreadProcessId(IntPtr hwnd, out int pid);

    [DllImport("iphlpapi", SetLastError = true)]
    public static extern uint GetExtendedTcpTable(byte[]? table, ref int size, bool sort, int af, int tableClass, int reserved);
}
