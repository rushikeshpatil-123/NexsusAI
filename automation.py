
import subprocess
import os

# Application executable paths
APPS = {
    "chrome": r"C:\Program Files\Google\Chrome\Application\chrome.exe",

    "vscode": os.path.expandvars(
        r"%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe"
    ),

    "notepad": "notepad.exe",
    "calculator": "calc.exe"
}


def open_app(app_name):

    app_name = app_name.lower().strip()

    if app_name not in APPS:
        return f"Sorry, {app_name} is not supported."

    app_path = APPS[app_name]

    try:
        subprocess.Popen([app_path])
        return f"Successfully opened {app_name}!"

    except FileNotFoundError:
        return f"{app_name} executable not found."

    except Exception as e:
        return f"Error opening {app_name}: {e}"


def create_folder(folder_name):

    desktop = os.path.join(
        os.path.expanduser("~"),
        "Desktop"
    )

    path = os.path.join(desktop, folder_name)

    try:
        os.makedirs(path, exist_ok=True)
        return f"Folder created: {folder_name}"

    except Exception as e:
        return f"Error: {e}"


if __name__ == "__main__":

    print(open_app("chrome"))
    print(open_app("vscode"))
    print(open_app("notepad"))
    print(open_app("calculator"))

    print(create_folder("NEXSUS_Test"))
