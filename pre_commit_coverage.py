import os
import subprocess
import sys


def find_venv_python():
    """Find Python executable in venv, checking multiple locations."""
    script_dir = os.path.dirname(os.path.abspath(__file__))

    possible_venvs = [
        os.path.join(script_dir, ".venv", "bin", "python"),
        os.path.join(script_dir, ".venv", "bin", "python3"),
        os.path.join(script_dir, ".venv", "Scripts", "python.exe"),
    ]

    for venv_python in possible_venvs:
        if os.path.isfile(venv_python):
            return venv_python

    return sys.executable


def main():
    """Run pytest with coverage check."""
    python_exe = find_venv_python()

    script_dir = os.path.dirname(os.path.abspath(__file__))
    os.chdir(script_dir)

    result = subprocess.run(
        [python_exe, "-m", "pytest", "--cov=src", "--cov-fail-under=80", "-q"],
        capture_output=True,
        text=True,
        cwd=script_dir,
    )

    print(result.stdout)
    if result.stderr:
        print(result.stderr, file=sys.stderr)

    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
