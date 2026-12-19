// Lançador do News Search (NewsSearch.exe na pasta da instalação): caminho estável para atalhos, menu Iniciar e
// inicialização com o Windows, independente da versão ativa.
//
// current.json  {"version": "1.0.6", "previous": "1.0.5", ...}  → inicia app\<version>\NewsSearchApp.exe
// pending.txt   gravado pelo atualizador ao trocar de versão; o aplicativo o apaga ao confirmar a inicialização.
//               Se a versão nova não confirmar em 2 tentativas (queda de energia, falha ao abrir), o lançador volta
//               sozinho para a versão anterior (mantida pelo atualizador até a próxima atualização).
// Compilado com o csc.exe do .NET Framework 4 (presente no Windows 10/11): sem dependências.
using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;

[assembly: System.Reflection.AssemblyTitle("News Search")]
[assembly: System.Reflection.AssemblyProduct("News Search")]
[assembly: System.Reflection.AssemblyDescription("News Search")]

static class Launcher
{
    const string AppExe = "NewsSearchApp.exe";

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern int MessageBoxW(IntPtr h, string text, string caption, uint type);

    static string Log(string dir, string msg)
    {
        try
        {
            string home = Environment.GetEnvironmentVariable("NEWS_SEARCH_HOME");
            if (string.IsNullOrEmpty(home))
                home = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "NewsSearch");
            string logs = Path.Combine(home, "data", "logs");
            Directory.CreateDirectory(logs);
            File.AppendAllText(Path.Combine(logs, "launcher.log"),
                DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + " " + msg + Environment.NewLine, Encoding.UTF8);
        }
        catch (Exception) { }
        return msg;
    }

    static string Field(string json, string name)
    {
        Match m = Regex.Match(json, "\"" + name + "\"\\s*:\\s*\"([0-9A-Za-z.\\-+]+)\"");
        return m.Success ? m.Groups[1].Value : null;
    }

    static bool Valid(string dir, string v)
    {
        return !string.IsNullOrEmpty(v) && Regex.IsMatch(v, "^[0-9]+\\.[0-9]+\\.[0-9]+$")
            && File.Exists(Path.Combine(dir, "app", v, AppExe));
    }

    static void WriteCurrent(string dir, string version, string previous)
    {
        string json = "{\"version\": \"" + version + "\", \"previous\": " + (previous == null ? "null" : "\"" + previous + "\"")
            + ", \"updated\": \"" + DateTime.Now.ToString("yyyy-MM-ddTHH:mm:ss") + "\", \"by\": \"launcher\"}";
        string tmp = Path.Combine(dir, "current.json.tmp");
        File.WriteAllText(tmp, json, new UTF8Encoding(false));
        string cur = Path.Combine(dir, "current.json");
        if (File.Exists(cur)) File.Replace(tmp, cur, null); else File.Move(tmp, cur);
    }

    static string Quote(string a)
    {
        if (a.Length > 0 && a.IndexOfAny(new[] { ' ', '\t', '"' }) < 0) return a;
        StringBuilder b = new StringBuilder("\"");
        int slashes = 0;
        foreach (char c in a)
        {
            if (c == '\\') { slashes++; continue; }
            if (c == '"') { b.Append('\\', slashes * 2 + 1); b.Append('"'); slashes = 0; continue; }
            b.Append('\\', slashes); slashes = 0; b.Append(c);
        }
        b.Append('\\', slashes * 2);
        return b.Append('"').ToString();
    }

    static int Main(string[] args)
    {
        string dir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
        // cópia dentro de app\<versão>\ (usada pelo atualizador para se renovar): o lançador real fica 2 níveis acima
        if (!File.Exists(Path.Combine(dir, "current.json")) && File.Exists(Path.Combine(dir, AppExe)))
        {
            string up = Path.GetFullPath(Path.Combine(dir, "..", ".."));
            if (File.Exists(Path.Combine(up, "current.json"))) dir = up;
        }
        string version = null, previous = null;
        try
        {
            string json = File.ReadAllText(Path.Combine(dir, "current.json"));
            version = Field(json, "version");
            previous = Field(json, "previous");
        }
        catch (Exception e) { Log(dir, "current.json ilegível: " + e.Message); }

        string pending = Path.Combine(dir, "pending.txt");
        try
        {
            if (File.Exists(pending))
            {
                int n = 0;
                int.TryParse(File.ReadAllText(pending).Trim(), out n);
                if (n >= 2 && Valid(dir, previous) && previous != version)
                {
                    Log(dir, "versão " + version + " não confirmou a inicialização em " + n + " tentativas: voltando para " + previous);
                    WriteCurrent(dir, previous, null);
                    version = previous;
                    File.Delete(pending);
                }
                else File.WriteAllText(pending, (n + 1).ToString());
            }
        }
        catch (Exception e) { Log(dir, "pending.txt: " + e.Message); }

        if (!Valid(dir, version))
        {
            string found = null;
            if (Valid(dir, previous)) found = previous;
            else if (Directory.Exists(Path.Combine(dir, "app")))
                foreach (string d in Directory.GetDirectories(Path.Combine(dir, "app")))
                {
                    string v = Path.GetFileName(d);
                    if (Valid(dir, v) && (found == null || new Version(v) > new Version(found))) found = v;
                }
            if (found == null)
            {
                MessageBoxW(IntPtr.Zero, Log(dir, "A instalação do News Search está incompleta (versão " + (version ?? "?")
                    + " não encontrada).") + "\n\nExecute o NewsSearch-Repair.exe (na pasta da instalação ou no menu Iniciar) "
                    + "para restaurá-la. Seus dados e preferências são preservados.", "News Search", 0x30);
                return 3;
            }
            Log(dir, "versão " + (version ?? "?") + " ausente: usando " + found);
            try { WriteCurrent(dir, found, null); } catch (Exception) { }
            version = found;
        }

        StringBuilder cmd = new StringBuilder();
        foreach (string a in args) cmd.Append(cmd.Length > 0 ? " " : "").Append(Quote(a));
        string exe = Path.Combine(dir, "app", version, AppExe);
        try
        {
            ProcessStartInfo psi = new ProcessStartInfo(exe, cmd.ToString());
            psi.UseShellExecute = false;
            psi.WorkingDirectory = Path.GetDirectoryName(exe);
            Process.Start(psi);
            return 0;
        }
        catch (Exception e)
        {
            MessageBoxW(IntPtr.Zero, Log(dir, "Não foi possível iniciar o News Search: " + e.Message)
                + "\n\nExecute o NewsSearch-Repair.exe para restaurar a instalação.", "News Search", 0x10);
            return 4;
        }
    }
}
