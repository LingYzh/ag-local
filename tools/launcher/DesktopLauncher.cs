using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Diagnostics;
using Microsoft.Win32.SafeHandles;

internal static class DesktopLauncher
{
    private const string ProductName = "Masurca Regulus";
    private const string ExecutableName = "MasurcaRegulus.exe";
    private const int MaximumMetadataBytes = 65536;
    private const int MaximumJsonDepth = 64;
    private const uint GenericRead = 0x80000000;
    private const uint ReadAttributes = 0x00000080;
    private const uint ShareRead = 0x00000001;
    private const uint OpenExisting = 3;
    private const uint FlagOpenReparsePoint = 0x00200000;
    private const uint FlagBackupSemantics = 0x02000000;
    private const uint FlagSequentialScan = 0x08000000;
    private const uint AttributeDirectory = 0x00000010;
    private const uint AttributeReparsePoint = 0x00000400;

    [STAThread]
    public static int Main(string[] args)
    {
        bool verifyOnly = args != null && args.Length == 1 && String.Equals(args[0], "--verify", StringComparison.Ordinal);
        if (args == null || (args.Length != 0 && !verifyOnly))
        {
            return ReportFailure(new LauncherException(2, "E101", "Only the optional --verify switch is accepted. Remove other launch arguments."), false);
        }

        try
        {
            string root = Path.GetFullPath(AppDomain.CurrentDomain.BaseDirectory);
            if (verifyOnly)
            {
                Verify(root);
                return 0;
            }

            using (VerifiedPackage package = OpenVerifiedPackage(root))
            {
                package.Start();
            }
            return 0;
        }
        catch (LauncherException ex)
        {
            return ReportFailure(ex, verifyOnly);
        }
        catch (Exception)
        {
            return ReportFailure(new LauncherException(90, "E900", "An unexpected launcher error occurred. Check the local package and try again."), verifyOnly);
        }
    }

    internal static void Verify(string root)
    {
        using (VerifiedPackage package = OpenVerifiedPackage(root))
        {
        }
    }

    private static int ReportFailure(LauncherException error, bool verifyOnly)
    {
#if LAUNCHER_TEST
        Console.Error.WriteLine(error.ErrorCode + ": " + error.Message);
#else
        if (verifyOnly)
        {
            return error.ExitCode;
        }
        else
        {
            string text = "\u684c\u9762\u5ba2\u6237\u7aef\u542f\u52a8\u5931\u8d25\u3002\r\n\r\n" +
                GetChineseMessage(error.ErrorCode) + "\r\n\r\n\u9519\u8bef\u4ee3\u7801\uff1a" + error.ErrorCode;
            try
            {
                System.Windows.Forms.MessageBox.Show(text, "Masurca Regulus", System.Windows.Forms.MessageBoxButtons.OK,
                    System.Windows.Forms.MessageBoxIcon.Error);
            }
            catch (Exception)
            {
            }
        }
#endif
        return error.ExitCode;
    }

    private static string GetChineseMessage(string errorCode)
    {
        switch (errorCode)
        {
            case "E101": return "\u542f\u52a8\u5668\u4e0d\u63a5\u53d7\u5176\u4ed6\u542f\u52a8\u53c2\u6570\uff0c\u8bf7\u79fb\u9664\u5176\u4ed6\u53c2\u6570\u540e\u91cd\u8bd5\u3002";
            case "E201": return "\u684c\u9762\u5305\u6821\u9a8c\u4fe1\u606f\u7f3a\u5931\u6216\u683c\u5f0f\u65e0\u6548\uff0c\u8bf7\u91cd\u65b0\u6784\u5efa\u684c\u9762\u5ba2\u6237\u7aef\u5305\u3002";
            case "E202": return "\u684c\u9762\u5305\u8def\u5f84\u6216\u7a0b\u5e8f\u540d\u79f0\u4e0d\u7b26\u5408\u5b89\u5168\u6821\u9a8c\uff0c\u8bf7\u5c06\u5ba2\u6237\u7aef\u5305\u6062\u590d\u5230 desktop\\out \u76ee\u5f55\u4e0b\u5e76\u91cd\u65b0\u6784\u5efa\u3002";
            case "E203": return "\u684c\u9762\u5305\u7f3a\u5c11\u5fc5\u9700\u6587\u4ef6\uff0c\u8bf7\u91cd\u65b0\u6784\u5efa\u684c\u9762\u5ba2\u6237\u7aef\u5305\u3002";
            case "E204": return "\u5ba2\u6237\u7aef\u7a0b\u5e8f\u6821\u9a8c\u5931\u8d25\uff0c\u8bf7\u91cd\u65b0\u6784\u5efa\u684c\u9762\u5ba2\u6237\u7aef\u5305\u3002";
            case "E205": return "\u5ba2\u6237\u7aef\u8d44\u6e90\u5f52\u6863\u6587\u4ef6\u6821\u9a8c\u5931\u8d25\uff0c\u8bf7\u91cd\u65b0\u6784\u5efa\u684c\u9762\u5ba2\u6237\u7aef\u5305\u3002";
            case "E206": return "\u672c\u5730\u8fd0\u884c\u65f6\u914d\u7f6e\u6821\u9a8c\u5931\u8d25\uff0c\u8bf7\u91cd\u65b0\u6784\u5efa\u684c\u9762\u5ba2\u6237\u7aef\u5305\u3002";
            case "E207": return "Windows \u65e0\u6cd5\u8bfb\u53d6\u684c\u9762\u5305\u6587\u4ef6\uff0c\u8bf7\u68c0\u67e5\u6587\u4ef6\u6743\u9650\u540e\u91cd\u8bd5\u3002";
            case "E208": return "Windows \u65e0\u6cd5\u542f\u52a8\u5ba2\u6237\u7aef\uff0c\u8bf7\u68c0\u67e5\u7a0b\u5e8f\u6743\u9650\u540e\u91cd\u8bd5\u3002";
            default: return "\u8bf7\u68c0\u67e5\u672c\u5730\u684c\u9762\u5ba2\u6237\u7aef\u5305\u5e76\u91cd\u8bd5\u3002";
        }
    }

    private static VerifiedPackage OpenVerifiedPackage(string root)
    {
        List<SafeFileHandle> directoryHandles = new List<SafeFileHandle>();
        List<FileStream> fileHandles = new List<FileStream>();
        try
        {
            string repositoryRoot = NormalizeDirectory(root, "E202");
            string volumeRoot = Path.GetPathRoot(repositoryRoot);
            if (String.IsNullOrEmpty(volumeRoot) || volumeRoot.Length != 3 || volumeRoot[1] != ':')
            {
                throw new LauncherException(10, "E202", "The launcher repository must be located on a local drive.");
            }
            string currentRoot = volumeRoot;
            directoryHandles.Add(OpenStableDirectory(currentRoot, "E202"));
            string relativeRoot = repositoryRoot.Substring(volumeRoot.Length);
            string[] rootParts = relativeRoot.Split(new char[] { Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar }, StringSplitOptions.RemoveEmptyEntries);
            for (int i = 0; i < rootParts.Length; i++)
            {
                currentRoot = Path.Combine(currentRoot, rootParts[i]);
                directoryHandles.Add(OpenStableDirectory(currentRoot, "E202"));
            }

            string desktopDirectory = Path.Combine(repositoryRoot, "desktop");
            directoryHandles.Add(OpenStableDirectory(desktopDirectory, "E202"));
            string outputRoot = Path.Combine(desktopDirectory, "out");
            directoryHandles.Add(OpenStableDirectory(outputRoot, "E202"));

            string metadataPath = Path.Combine(outputRoot, "latest-package.json");
            FileStream metadataStream = OpenStableFile(metadataPath, "E201");
            fileHandles.Add(metadataStream);
            Dictionary<string, object> metadata = ReadMetadata(metadataStream);

            string productName = RequiredString(metadata, "productName");
            if (!String.Equals(productName, ProductName, StringComparison.Ordinal))
            {
                throw new LauncherException(10, "E202", "Package metadata names a different product. Build a valid desktop package.");
            }

            string packageDirectory;
            try
            {
                packageDirectory = NormalizeDirectory(RequiredString(metadata, "directory"), "E202");
            }
            catch (LauncherException)
            {
                throw;
            }
            catch (Exception)
            {
                throw new LauncherException(10, "E202", "Package metadata contains an invalid package directory. Build a valid desktop package.");
            }

            string outputPrefix = EnsureTrailingSeparator(outputRoot);
            if (!packageDirectory.StartsWith(outputPrefix, StringComparison.OrdinalIgnoreCase))
            {
                throw new LauncherException(10, "E202", "The package directory must be inside desktop/out. Restore a repository-managed package.");
            }

            string relativePackage = packageDirectory.Substring(outputPrefix.Length);
            if (relativePackage.Length == 0)
            {
                throw new LauncherException(10, "E202", "The package directory must be inside desktop/out. Restore a repository-managed package.");
            }

            string currentDirectory = outputRoot;
            string[] packageParts = relativePackage.Split(new char[] { Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar }, StringSplitOptions.RemoveEmptyEntries);
            if (packageParts.Length == 0)
            {
                throw new LauncherException(10, "E202", "The package directory is invalid. Build a valid desktop package.");
            }
            for (int i = 0; i < packageParts.Length; i++)
            {
                if (packageParts[i] == "." || packageParts[i] == "..")
                {
                    throw new LauncherException(10, "E202", "The package directory contains an unsafe path component.");
                }
                currentDirectory = Path.Combine(currentDirectory, packageParts[i]);
                directoryHandles.Add(OpenStableDirectory(currentDirectory, "E203"));
            }

            string resourcesDirectory = Path.Combine(packageDirectory, "resources");
            directoryHandles.Add(OpenStableDirectory(resourcesDirectory, "E203"));

            string executable = NormalizeFile(RequiredString(metadata, "executable"), "E202");
            string expectedExecutable = Path.GetFullPath(Path.Combine(packageDirectory, ExecutableName));
            if (!String.Equals(executable, expectedExecutable, StringComparison.OrdinalIgnoreCase))
            {
                throw new LauncherException(10, "E202", "Package metadata must name the fixed MasurcaRegulus.exe file.");
            }

            string asarPath = Path.Combine(resourcesDirectory, "app.asar");
            string runtimePath = Path.Combine(resourcesDirectory, "local-runtime.json");
            string executableHash = RequiredHash(metadata, "executableSha256");
            string asarHash = RequiredHash(metadata, "asarSha256");
            string runtimeHash = RequiredHash(metadata, "localRuntimeSha256");

            FileStream executableStream = OpenStableFile(executable, "E203");
            fileHandles.Add(executableStream);
            FileStream asarStream = OpenStableFile(asarPath, "E203");
            fileHandles.Add(asarStream);
            FileStream runtimeStream = OpenStableFile(runtimePath, "E203");
            fileHandles.Add(runtimeStream);

            VerifyHash(executableStream, executableHash, "E204");
            VerifyHash(asarStream, asarHash, "E205");
            VerifyHash(runtimeStream, runtimeHash, "E206");

            return new VerifiedPackage(packageDirectory, executable, directoryHandles, fileHandles);
        }
        catch (LauncherException)
        {
            DisposeHandles(fileHandles, directoryHandles);
            throw;
        }
        catch (UnauthorizedAccessException)
        {
            DisposeHandles(fileHandles, directoryHandles);
            throw new LauncherException(12, "E207", "Windows denied access to a package file. Check its permissions and try again.");
        }
        catch (FileNotFoundException)
        {
            DisposeHandles(fileHandles, directoryHandles);
            throw new LauncherException(11, "E203", "A required package file is missing. Build a new desktop package.");
        }
        catch (DirectoryNotFoundException)
        {
            DisposeHandles(fileHandles, directoryHandles);
            throw new LauncherException(11, "E203", "A required package directory is missing. Build a new desktop package.");
        }
        catch (Exception)
        {
            DisposeHandles(fileHandles, directoryHandles);
            throw new LauncherException(10, "E202", "Package metadata or paths are invalid. Build a valid desktop package.");
        }
    }

    private static Dictionary<string, object> ReadMetadata(FileStream stream)
    {
        if (stream.Length > MaximumMetadataBytes)
        {
            throw new LauncherException(10, "E201", "Package metadata is too large. Build a valid desktop package.");
        }

        byte[] bytes = new byte[(int)stream.Length];
        stream.Position = 0;
        int offset = 0;
        while (offset < bytes.Length)
        {
            int count = stream.Read(bytes, offset, bytes.Length - offset);
            if (count <= 0)
            {
                throw new LauncherException(10, "E201", "Package metadata could not be read. Build a valid desktop package.");
            }
            offset += count;
        }
        if (stream.ReadByte() != -1)
        {
            throw new LauncherException(10, "E201", "Package metadata is too large. Build a valid desktop package.");
        }

        string json;
        try
        {
            json = new UTF8Encoding(false, true).GetString(bytes);
        }
        catch (DecoderFallbackException)
        {
            throw new LauncherException(10, "E201", "Package metadata is not valid UTF-8. Build a valid desktop package.");
        }

        try
        {
            StrictJsonParser parser = new StrictJsonParser(json);
            object parsed = parser.Parse();
            Dictionary<string, object> result = parsed as Dictionary<string, object>;
            if (result == null)
            {
                throw new JsonFormatException();
            }
            return result;
        }
        catch (JsonFormatException)
        {
            throw new LauncherException(10, "E201", "Package metadata is malformed or contains duplicate fields. Build a valid desktop package.");
        }
    }

    private static string RequiredString(Dictionary<string, object> metadata, string name)
    {
        object value;
        if (!metadata.TryGetValue(name, out value) || !(value is string) || String.IsNullOrEmpty((string)value))
        {
            throw new LauncherException(10, "E201", "Package metadata is missing a required string field. Build a valid desktop package.");
        }
        return (string)value;
    }

    private static string RequiredHash(Dictionary<string, object> metadata, string name)
    {
        string value = RequiredString(metadata, name);
        if (!Regex.IsMatch(value, "\\A[a-fA-F0-9]{64}\\z", RegexOptions.CultureInvariant))
        {
            throw new LauncherException(10, "E201", "Package metadata contains an invalid SHA-256 value. Build a valid desktop package.");
        }
        return value;
    }

    private static string NormalizeDirectory(string path, string errorCode)
    {
        if (String.IsNullOrEmpty(path) || path.IndexOf('\0') >= 0 || !IsFullyQualifiedLocalPath(path))
        {
            throw new LauncherException(10, errorCode, "Package metadata contains an invalid directory path.");
        }
        string fullPath = Path.GetFullPath(path);
        string root = Path.GetPathRoot(fullPath);
        while (fullPath.Length > root.Length && (fullPath[fullPath.Length - 1] == Path.DirectorySeparatorChar || fullPath[fullPath.Length - 1] == Path.AltDirectorySeparatorChar))
        {
            fullPath = fullPath.Substring(0, fullPath.Length - 1);
        }
        return fullPath;
    }

    private static string NormalizeFile(string path, string errorCode)
    {
        if (String.IsNullOrEmpty(path) || path.IndexOf('\0') >= 0 || !IsFullyQualifiedLocalPath(path))
        {
            throw new LauncherException(10, errorCode, "Package metadata contains an invalid file path.");
        }
        return Path.GetFullPath(path);
    }

    private static bool IsFullyQualifiedLocalPath(string path)
    {
        return path.Length >= 3 &&
            ((path[0] >= 'A' && path[0] <= 'Z') || (path[0] >= 'a' && path[0] <= 'z')) &&
            path[1] == ':' &&
            (path[2] == Path.DirectorySeparatorChar || path[2] == Path.AltDirectorySeparatorChar);
    }

    private static string EnsureTrailingSeparator(string path)
    {
        if (path.EndsWith(Path.DirectorySeparatorChar.ToString(), StringComparison.Ordinal) || path.EndsWith(Path.AltDirectorySeparatorChar.ToString(), StringComparison.Ordinal))
        {
            return path;
        }
        return path + Path.DirectorySeparatorChar;
    }

    private static SafeFileHandle OpenStableDirectory(string path, string errorCode)
    {
        SafeFileHandle handle = CreateFile(path, ReadAttributes, ShareRead, IntPtr.Zero, OpenExisting,
            FlagOpenReparsePoint | FlagBackupSemantics, IntPtr.Zero);
        if (handle == null || handle.IsInvalid)
        {
            if (handle != null)
            {
                handle.Dispose();
            }
            throw new LauncherException(11, errorCode, "A required package directory is missing or unavailable. Check the local package.");
        }

        ByHandleFileInformation info;
        if (!GetFileInformationByHandle(handle, out info))
        {
            handle.Dispose();
            throw new LauncherException(12, "E207", "Windows denied access to a package directory. Check its permissions and try again.");
        }
        if ((info.FileAttributes & AttributeReparsePoint) != 0)
        {
            handle.Dispose();
            throw new LauncherException(10, "E202", "Package paths must not use symbolic links or junctions.");
        }
        if ((info.FileAttributes & AttributeDirectory) == 0)
        {
            handle.Dispose();
            throw new LauncherException(10, errorCode, "A package directory path refers to a file.");
        }
        return handle;
    }

    private static FileStream OpenStableFile(string path, string errorCode)
    {
        SafeFileHandle handle = CreateFile(path, GenericRead, ShareRead, IntPtr.Zero, OpenExisting,
            FlagOpenReparsePoint | FlagSequentialScan, IntPtr.Zero);
        if (handle == null || handle.IsInvalid)
        {
            if (handle != null)
            {
                handle.Dispose();
            }
            throw new LauncherException(11, errorCode, "A required package file is missing or unavailable. Build a new desktop package.");
        }

        ByHandleFileInformation info;
        if (!GetFileInformationByHandle(handle, out info))
        {
            handle.Dispose();
            throw new LauncherException(12, "E207", "Windows denied access to a package file. Check its permissions and try again.");
        }
        if ((info.FileAttributes & AttributeReparsePoint) != 0)
        {
            handle.Dispose();
            throw new LauncherException(10, "E202", "Package files must not be symbolic links or reparse points.");
        }
        if ((info.FileAttributes & AttributeDirectory) != 0)
        {
            handle.Dispose();
            throw new LauncherException(11, errorCode, "A required package file path refers to a directory.");
        }

        try
        {
            return new FileStream(handle, FileAccess.Read, 65536, false);
        }
        catch (Exception)
        {
            handle.Dispose();
            throw new LauncherException(12, "E207", "Windows could not open a package file. Check its permissions and try again.");
        }
    }

    private static void VerifyHash(FileStream stream, string expectedHash, string errorCode)
    {
        stream.Position = 0;
        string actualHash;
        using (SHA256 sha = SHA256.Create())
        {
            byte[] hash = sha.ComputeHash(stream);
            StringBuilder builder = new StringBuilder(hash.Length * 2);
            for (int i = 0; i < hash.Length; i++)
            {
                builder.Append(hash[i].ToString("x2"));
            }
            actualHash = builder.ToString();
        }
        if (!String.Equals(actualHash, expectedHash, StringComparison.OrdinalIgnoreCase))
        {
            throw new LauncherException(13, errorCode, "A package file does not match its recorded SHA-256. Build a new desktop package.");
        }
    }

    private static void DisposeHandles(List<FileStream> fileHandles, List<SafeFileHandle> directoryHandles)
    {
        for (int i = fileHandles.Count - 1; i >= 0; i--)
        {
            fileHandles[i].Dispose();
        }
        for (int i = directoryHandles.Count - 1; i >= 0; i--)
        {
            directoryHandles[i].Dispose();
        }
    }

    private sealed class VerifiedPackage : IDisposable
    {
        private readonly string packageDirectory;
        private readonly string executable;
        private readonly List<SafeFileHandle> directoryHandles;
        private readonly List<FileStream> fileHandles;

        public VerifiedPackage(string packageDirectory, string executable, List<SafeFileHandle> directoryHandles, List<FileStream> fileHandles)
        {
            this.packageDirectory = packageDirectory;
            this.executable = executable;
            this.directoryHandles = directoryHandles;
            this.fileHandles = fileHandles;
        }

        public void Start()
        {
            ProcessStartInfo startInfo = new ProcessStartInfo();
            startInfo.FileName = executable;
            startInfo.WorkingDirectory = packageDirectory;
            startInfo.UseShellExecute = false;
            startInfo.CreateNoWindow = false;
            startInfo.EnvironmentVariables.Remove("ELECTRON_RUN_AS_NODE");
            startInfo.EnvironmentVariables.Remove("NODE_OPTIONS");
            try
            {
                Process child = Process.Start(startInfo);
                if (child == null)
                {
                    throw new LauncherException(20, "E208", "Windows did not create the desktop client process. Check the package and try again.");
                }
                child.Dispose();
            }
            catch (LauncherException)
            {
                throw;
            }
            catch (Exception)
            {
                throw new LauncherException(20, "E208", "Windows could not start the desktop client. Check its permissions and try again.");
            }
        }

        public void Dispose()
        {
            DisposeHandles(fileHandles, directoryHandles);
        }
    }

    private sealed class LauncherException : Exception
    {
        public readonly int ExitCode;
        public readonly string ErrorCode;

        public LauncherException(int exitCode, string errorCode, string message)
            : base(message)
        {
            ExitCode = exitCode;
            ErrorCode = errorCode;
        }
    }

    private sealed class JsonFormatException : Exception
    {
    }

    private sealed class JsonNumber
    {
        public readonly string Text;

        public JsonNumber(string text)
        {
            Text = text;
        }
    }

    private sealed class StrictJsonParser
    {
        private readonly string text;
        private int position;

        public StrictJsonParser(string text)
        {
            this.text = text;
            position = 0;
        }

        public object Parse()
        {
            SkipWhitespace();
            object value = ParseValue(0);
            SkipWhitespace();
            if (position != text.Length)
            {
                throw new JsonFormatException();
            }
            return value;
        }

        private object ParseValue(int depth)
        {
            if (depth > MaximumJsonDepth) throw new JsonFormatException();
            SkipWhitespace();
            if (position >= text.Length)
            {
                throw new JsonFormatException();
            }
            char current = text[position];
            if (current == '{') return ParseObject(depth);
            if (current == '[') return ParseArray(depth);
            if (current == '"') return ParseString();
            if (current == 't') return ParseLiteral("true", true);
            if (current == 'f') return ParseLiteral("false", false);
            if (current == 'n') return ParseLiteral("null", null);
            if (current == '-' || (current >= '0' && current <= '9')) return ParseNumber();
            throw new JsonFormatException();
        }

        private Dictionary<string, object> ParseObject(int depth)
        {
            Expect('{');
            SkipWhitespace();
            Dictionary<string, object> values = new Dictionary<string, object>(StringComparer.Ordinal);
            if (TryConsume('}')) return values;
            while (true)
            {
                SkipWhitespace();
                if (position >= text.Length || text[position] != '"') throw new JsonFormatException();
                string name = ParseString();
                SkipWhitespace();
                Expect(':');
                object value = ParseValue(depth + 1);
                if (values.ContainsKey(name)) throw new JsonFormatException();
                values.Add(name, value);
                SkipWhitespace();
                if (TryConsume('}')) return values;
                Expect(',');
            }
        }

        private List<object> ParseArray(int depth)
        {
            Expect('[');
            SkipWhitespace();
            List<object> values = new List<object>();
            if (TryConsume(']')) return values;
            while (true)
            {
                values.Add(ParseValue(depth + 1));
                SkipWhitespace();
                if (TryConsume(']')) return values;
                Expect(',');
            }
        }

        private string ParseString()
        {
            Expect('"');
            StringBuilder value = new StringBuilder();
            while (position < text.Length)
            {
                char current = text[position++];
                if (current == '"') return value.ToString();
                if (current < 0x20) throw new JsonFormatException();
                if (current != '\\')
                {
                    value.Append(current);
                    continue;
                }
                if (position >= text.Length) throw new JsonFormatException();
                char escaped = text[position++];
                switch (escaped)
                {
                    case '"': value.Append('"'); break;
                    case '\\': value.Append('\\'); break;
                    case '/': value.Append('/'); break;
                    case 'b': value.Append('\b'); break;
                    case 'f': value.Append('\f'); break;
                    case 'n': value.Append('\n'); break;
                    case 'r': value.Append('\r'); break;
                    case 't': value.Append('\t'); break;
                    case 'u': value.Append(ParseUnicodeEscape()); break;
                    default: throw new JsonFormatException();
                }
            }
            throw new JsonFormatException();
        }

        private char ParseUnicodeEscape()
        {
            if (position + 4 > text.Length) throw new JsonFormatException();
            int value = 0;
            for (int i = 0; i < 4; i++)
            {
                char c = text[position++];
                int digit;
                if (c >= '0' && c <= '9') digit = c - '0';
                else if (c >= 'a' && c <= 'f') digit = c - 'a' + 10;
                else if (c >= 'A' && c <= 'F') digit = c - 'A' + 10;
                else throw new JsonFormatException();
                value = (value * 16) + digit;
            }
            return (char)value;
        }

        private object ParseNumber()
        {
            int start = position;
            if (TryConsume('-') && position >= text.Length) throw new JsonFormatException();
            if (TryConsume('0'))
            {
                if (position < text.Length && IsDigit(text[position])) throw new JsonFormatException();
            }
            else
            {
                if (position >= text.Length || text[position] < '1' || text[position] > '9') throw new JsonFormatException();
                while (position < text.Length && IsDigit(text[position])) position++;
            }
            if (TryConsume('.'))
            {
                if (position >= text.Length || !IsDigit(text[position])) throw new JsonFormatException();
                while (position < text.Length && IsDigit(text[position])) position++;
            }
            if (position < text.Length && (text[position] == 'e' || text[position] == 'E'))
            {
                position++;
                if (position < text.Length && (text[position] == '+' || text[position] == '-')) position++;
                if (position >= text.Length || !IsDigit(text[position])) throw new JsonFormatException();
                while (position < text.Length && IsDigit(text[position])) position++;
            }
            return new JsonNumber(text.Substring(start, position - start));
        }

        private object ParseLiteral(string literal, object value)
        {
            if (position + literal.Length > text.Length || String.CompareOrdinal(text, position, literal, 0, literal.Length) != 0)
            {
                throw new JsonFormatException();
            }
            position += literal.Length;
            return value;
        }

        private void Expect(char expected)
        {
            if (position >= text.Length || text[position] != expected) throw new JsonFormatException();
            position++;
        }

        private bool TryConsume(char value)
        {
            if (position < text.Length && text[position] == value)
            {
                position++;
                return true;
            }
            return false;
        }

        private void SkipWhitespace()
        {
            while (position < text.Length)
            {
                char value = text[position];
                if (value == ' ' || value == '\t' || value == '\r' || value == '\n') position++;
                else return;
            }
        }

        private static bool IsDigit(char value)
        {
            return value >= '0' && value <= '9';
        }
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct ByHandleFileInformation
    {
        public uint FileAttributes;
        public System.Runtime.InteropServices.ComTypes.FILETIME CreationTime;
        public System.Runtime.InteropServices.ComTypes.FILETIME LastAccessTime;
        public System.Runtime.InteropServices.ComTypes.FILETIME LastWriteTime;
        public uint VolumeSerialNumber;
        public uint FileSizeHigh;
        public uint FileSizeLow;
        public uint NumberOfLinks;
        public uint FileIndexHigh;
        public uint FileIndexLow;
    }

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern SafeFileHandle CreateFile(string fileName, uint desiredAccess, uint shareMode, IntPtr securityAttributes,
        uint creationDisposition, uint flagsAndAttributes, IntPtr templateFile);

    [DllImport("kernel32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool GetFileInformationByHandle(SafeFileHandle file, out ByHandleFileInformation information);
}
