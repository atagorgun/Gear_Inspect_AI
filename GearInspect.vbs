' GearInspect AI - developer launcher for Windows (double-click).
' Starts the application from this source folder with the project's .venv,
' without a console window. Nothing is downloaded or installed here.
' Setup once (PowerShell in this folder):
'   py -3.13 -m venv .venv
'   .\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Option Explicit

Dim fso, shell, root, pythonw, check, args, i, code

Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
root = fso.GetParentFolderName(WScript.ScriptFullName)
pythonw = fso.BuildPath(root, ".venv\Scripts\pythonw.exe")

Function Tr(text)
    ' Turkish letters are written as tokens so this file stays plain ASCII.
    text = Replace(text, "{i}", ChrW(305))
    text = Replace(text, "{I}", ChrW(304))
    text = Replace(text, "{s}", ChrW(351))
    text = Replace(text, "{g}", ChrW(287))
    text = Replace(text, "{u}", ChrW(252))
    text = Replace(text, "{o}", ChrW(246))
    text = Replace(text, "{c}", ChrW(231))
    Tr = text
End Function

Sub Fail(trText, enText)
    MsgBox Tr(trText) & vbCrLf & vbCrLf & enText & vbCrLf & vbCrLf & _
        "py -3.13 -m venv .venv" & vbCrLf & _
        ".\.venv\Scripts\python.exe -m pip install -e "".[dev]""", _
        vbExclamation, "GearInspect AI"
    WScript.Quit 1
End Sub

If Not fso.FileExists(pythonw) Then
    Fail "Python sanal ortam{i} bulunamad{i}: " & pythonw & vbCrLf & _
         "Bu klas{o}rde PowerShell a{c}{i}p a{s}a{g}{i}daki komutlar{i} bir kez {c}al{i}{s}t{i}r{i}n.", _
         "Virtual environment not found. Run these commands once in this folder:"
End If

shell.CurrentDirectory = root

' Quick check (no imports of heavy modules): is the project installed in .venv?
check = """" & pythonw & """ -c ""import importlib.util as u, sys; " & _
        "sys.exit(any(u.find_spec(m) is None for m in " & _
        "('gearinspect', 'PySide6', 'sqlalchemy', 'alembic', 'pdfplumber', 'pypdfium2', 'openpyxl')))"""
code = shell.Run(check, 0, True)
If code <> 0 Then
    Fail "GearInspect veya gerekli paketler .venv i{c}inde kurulu de{g}il ya da eksik." & vbCrLf & _
         "GitHub Desktop ile g{u}ncelledikten sonra a{s}a{g}{i}daki kurulum komutunu yeniden {c}al{i}{s}t{i}r{i}n.", _
         "GearInspect or a required package is missing in .venv. Re-run the install command after updating:"
End If

args = ""
For i = 0 To WScript.Arguments.Count - 1
    args = args & " """ & WScript.Arguments(i) & """"
Next

shell.Run """" & pythonw & """ -m gearinspect" & args, 0, False
