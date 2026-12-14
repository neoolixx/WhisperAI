Option Explicit
Dim shell, files, root, pythonw, quote
Set shell = CreateObject("WScript.Shell")
Set files = CreateObject("Scripting.FileSystemObject")
root = files.GetParentFolderName(WScript.ScriptFullName)
pythonw = root & "\.venv\Scripts\pythonw.exe"
quote = Chr(34)
If Not files.FileExists(pythonw) Then
    MsgBox "Run setup.bat once before starting WhisperAI.", vbInformation, "WhisperAI"
    WScript.Quit 1
End If
shell.CurrentDirectory = root
shell.Run quote & pythonw & quote & " " & quote & root & "\main.py" & quote, 0, False
