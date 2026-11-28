using System.Windows;

namespace DS2PracticeTool;

public partial class App : Application
{
    static Mutex? _single;

    protected override void OnStartup(StartupEventArgs e)
    {
        _single = new Mutex(true, "DS2PracticeTool-single-instance", out bool first);
        if (!first)
        {
            MessageBox.Show("The DS2 Practice Tool is already running.", "DS2 Practice Tool");
            Shutdown();
            return;
        }
        base.OnStartup(e);
        // DS2PT_SOFTWARE=1 (or --software): draw without the graphics card, for machines where the window stays blank
        if (e.Args.Contains("--software") || Environment.GetEnvironmentVariable("DS2PT_SOFTWARE") == "1")
            System.Windows.Media.RenderOptions.ProcessRenderMode = System.Windows.Interop.RenderMode.SoftwareOnly;
        var w = new MainWindow();
        if (e.Args.Length == 2 && e.Args[0] == "--render")
        {
            // development check: draw the window into a PNG after three seconds, then close
            var timer = new System.Windows.Threading.DispatcherTimer { Interval = TimeSpan.FromSeconds(3) };
            timer.Tick += (_, _) =>
            {
                timer.Stop();
                var bmp = new System.Windows.Media.Imaging.RenderTargetBitmap((int)w.ActualWidth, (int)w.ActualHeight, 96, 96,
                    System.Windows.Media.PixelFormats.Pbgra32);
                bmp.Render(w);
                var enc = new System.Windows.Media.Imaging.PngBitmapEncoder();
                enc.Frames.Add(System.Windows.Media.Imaging.BitmapFrame.Create(bmp));
                using (var f = System.IO.File.Create(e.Args[1])) enc.Save(f);
                w.Close();
            };
            timer.Start();
        }
        w.Show();
    }
}
