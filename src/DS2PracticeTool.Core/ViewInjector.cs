using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;

namespace DS2PracticeTool.Core;

/// <summary>Loads the view DLL into a process: LoadLibraryW on a thread started in it (route A of DLL-PLAN.md, the
/// same as tools\probe_inject.py). There is no unload: the DLL stays until the game closes, and a new build only
/// loads after a full game restart. The checks for the game (version, offline) are the caller's: ViewController.</summary>
public static class ViewInjector
{
    public const string DllName = "ds2pt_view.dll";
    public const string ProbeName = "ds2pt_probe.dll";

    /// <summary>the DLL shipped next to the app (copied there by the build).</summary>
    public static string ShippedDll => Path.Combine(AppContext.BaseDirectory, DllName);
    /// <summary>where the loaded copy and its log live (the game keeps the file it loaded open).</summary>
    public static string RunFolder => Path.Combine(AppContext.BaseDirectory, "run");
    public static string LogPath => Path.Combine(RunFolder, Path.ChangeExtension(DllName, ".log"));

    /// <summary>is a module of that file name loaded in the process?</summary>
    public static bool IsLoaded(int pid, string name)
    {
        try
        {
            using var p = Process.GetProcessById(pid);
            foreach (ProcessModule m in p.Modules)
                using (m)
                    if (string.Equals(m.ModuleName, name, StringComparison.OrdinalIgnoreCase)) return true;
        }
        catch (Exception e) when (e is ArgumentException or InvalidOperationException or System.ComponentModel.Win32Exception) { }
        return false;
    }

    /// <summary>copy the DLL into the folder and return the copy's path. A copy a game still holds can't be
    /// replaced; it is used as it is (that game already has it loaded, or will load the same build).</summary>
    public static string Stage(string source, string folder)
    {
        if (!File.Exists(source)) throw new FileNotFoundException($"the view DLL is not next to the app ({source}): build dll\\view first");
        Directory.CreateDirectory(folder);
        var dst = Path.Combine(folder, Path.GetFileName(source));
        try { File.Copy(source, dst, true); }
        catch (IOException) when (File.Exists(dst)) { WriteLog.Event($"view DLL: {dst} is in use; loading the copy already there"); }
        return dst;
    }

    /// <summary>LoadLibraryW(path) on a new thread in the process; throws with the reason if it did not load.</summary>
    public static void LoadInto(int pid, string path, uint timeoutMs = 10000)
    {
        var h = Native.OpenProcess(Native.PROCESS_CREATE_THREAD | Native.PROCESS_VM_OPERATION | Native.PROCESS_VM_READ |
                                   Native.PROCESS_VM_WRITE | Native.PROCESS_QUERY_INFORMATION, false, pid);
        if (h == IntPtr.Zero) throw new InvalidOperationException($"OpenProcess failed ({Marshal.GetLastWin32Error()}); is the game running as administrator?");
        try
        {
            var text = Encoding.Unicode.GetBytes(path + "\0");
            var mem = Native.VirtualAllocEx(h, IntPtr.Zero, text.Length, Native.MEM_COMMIT | Native.MEM_RESERVE, Native.PAGE_READWRITE);
            if (mem == IntPtr.Zero) throw new InvalidOperationException($"VirtualAllocEx failed ({Marshal.GetLastWin32Error()})");
            bool started = false, threadDone = false;
            try
            {
                if (!Native.WriteProcessMemory(h, mem, text, text.Length, out _))
                    throw new InvalidOperationException($"WriteProcessMemory failed ({Marshal.GetLastWin32Error()})");
                // kernel32 sits at the same address in every process of this boot
                var load = Native.GetProcAddress(Native.GetModuleHandleW("kernel32.dll"), "LoadLibraryW");
                if (load == IntPtr.Zero) throw new InvalidOperationException("LoadLibraryW not found");
                var th = Native.CreateRemoteThread(h, IntPtr.Zero, 0, load, mem, 0, out _);
                if (th == IntPtr.Zero) throw new InvalidOperationException($"CreateRemoteThread failed ({Marshal.GetLastWin32Error()})");
                started = true;
                try
                {
                    if (Native.WaitForSingleObject(th, timeoutMs) != Native.WAIT_OBJECT_0)
                        throw new TimeoutException($"LoadLibrary did not return within {timeoutMs / 1000} s");
                    threadDone = true;
                    Native.GetExitCodeThread(th, out var code);
                    if (code == 0) throw new InvalidOperationException("LoadLibrary returned 0: the DLL did not load (see its log, if any)");
                }
                finally { Native.CloseHandle(th); }
            }
            finally
            {
                // the path must stay while the thread may still read it
                if (!started || threadDone) Native.VirtualFreeEx(h, mem, 0, Native.MEM_RELEASE);
            }
        }
        finally { Native.CloseHandle(h); }
    }
}
