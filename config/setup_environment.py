import json
import logging
import os
import subprocess
import urllib.request
from getpass import getpass
from pathlib import Path
from shlex import quote
from typing import Any

logger = logging.getLogger(__name__)

PATH = Path(__file__)

DEVCONTAINER_DIRECTORY = Path(".devcontainer").resolve()
ENVIRONMENTS_OBJECT_PATH = (DEVCONTAINER_DIRECTORY / "environments.json").resolve()
ENVIRONMENT_TEMPLATE_DIRECTORY = (DEVCONTAINER_DIRECTORY / "templates").resolve()

PROJECT_DIRECTORY = DEVCONTAINER_DIRECTORY.parent
ENVIRONMENT_DESTINATION_DIRECTORY = (PROJECT_DIRECTORY / "env").resolve()

BASHRC_PATH = Path.home() / ".bashrc"

REQUIREMENT_FILES = [
    (PROJECT_DIRECTORY / "requirements.txt").resolve(),
]


Environments = dict[str, dict[str, str]]

SET_FILE_PATH_COMMAND = "export ENVIRONMENT_FILE_PATH="
SOURCE_ENV_FILE_COMMAND = "source $ENVIRONMENT_FILE_PATH\n"


def main():
    clearscreen()
    is_wanting_to_setup_accounts = yes_no_prompt("Do you want to setup environments?")
    if is_wanting_to_setup_accounts:
        setup_accounts()
    environment_files = list(ENVIRONMENT_DESTINATION_DIRECTORY.glob("*.env"))
    environment_names_to_file: dict[str, Path] = {e.name: e for e in environment_files}
    clearscreen()
    default_environment_options = list(environment_names_to_file.keys())
    default_environment_options.sort()
    default_environment_name = choose_from_list(
        default_environment_options, "Select a default environment file: "
    )
    default_environment_file = environment_names_to_file[default_environment_name]
    setup_bashrc(default_environment_file)

    is_wanting_to_setup_claude = yes_no_prompt("Do you want to setup Claude?")
    if is_wanting_to_setup_claude:
        api_key = load_or_prompt_api_key()
        setup_claude(api_key)

    pip_install_command = ["python", "-m", "pip", "install", "poetry"]
    subprocess.run(pip_install_command)

    poetry_install_command = ["poetry", "install"]
    subprocess.run(poetry_install_command)

    # Reload VS Code window to apply environment changes
    print("\nSetup complete! Reloading VS Code window...")
    reload_vscode_command = ["code", "--reuse-window", str(PROJECT_DIRECTORY)]
    subprocess.run(reload_vscode_command)


def clearscreen(numlines=100):
    if os.name == "posix":
        # Unix, Linux, macOS, BSD, etc.
        os.system("clear")
    elif os.name in ("nt", "dos", "ce"):
        # DOS/Windows
        os.system("CLS")
    else:
        # Fallback for other operating systems.
        print("\n" * numlines)


def yes_no_prompt(prompt_text="Do you want to continue? (y/N): ") -> bool:
    response = input(f"{prompt_text} (y/N): ").strip().lower()
    if response in ["y", "yes"]:
        return True
    return False


def setup_accounts():
    cyberark_token = get_cyberark_authorization_token()
    clearscreen()
    # chosen_csts_admin_account = choose_from_list(
    #     CSTS_ADMIN_ACCOUNTS, "Choose a default administrator account "
    # )
    # jenkins_api_token = getpass("Provide Jenkins API Token: ")
    # jenkins_account_information = {
    #     "JENKINS_API_USER": chosen_csts_admin_account,
    #     "JENKINS_API_KEY": jenkins_api_token,
    # }
    os.makedirs(ENVIRONMENT_DESTINATION_DIRECTORY, exist_ok=True)
    clearscreen()
    print("Setting up environment files")

    environments_definition = read_environments_json()
    for environment_name, secret_sources in environments_definition.items():
        print(f"Setting up {environment_name}")
        create_environment(
            # jenkins_account_information,
            environment_name,
            secret_sources,
            cyberark_token,
        )


def get_cyberark_authorization_token() -> str:
    clearscreen()
    print("Logging into Cyberark, please provide credentials")
    user_netid = input("netid: ")
    user_password = getpass("password: ")
    request_body = {
        "username": user_netid,
        "password": user_password,
        "concurrentSessions": True,
    }
    login_request = urllib.request.Request(
        method="POST",
        url="https://pvwa.dartmouth.edu/passwordvault/api/auth/radius/logon",
        data=json.dumps(request_body).encode(),
        headers={"Content-type": "application/json"},
    )
    print("Attempting to login to CyberArk. Look for a Duo push notification")
    try:
        response_body = send_request(login_request)
    except Exception as e:
        raise Exception(
            "Failed to login to CyberArk. Check that your password was correct and you are on the VPN"
        ) from e
    cyberark_token = response_body
    return cyberark_token


def send_request(request: urllib.request.Request) -> Any:
    with urllib.request.urlopen(request) as response:
        return json.load(response)


def choose_from_list(options: list, prompt_text="Please choose an option: "):
    assert len(options) > 0
    for index, option in enumerate(options, start=1):
        print(f"{index}. {option}")

    while True:
        try:
            choice = int(input(prompt_text))
            if 1 <= choice <= len(options):
                return options[choice - 1]
            else:
                print(f"Please enter a number between 1 and {len(options)}.")
        except ValueError:
            print("Please enter a valid number.")


def setup_bashrc(default_environment: Path):
    with BASHRC_PATH.open("r") as bashrc_file:
        bashrc_lines = bashrc_file.readlines()
    bashrc_contents = "\n".join(bashrc_lines)

    if SET_FILE_PATH_COMMAND not in bashrc_contents:
        bashrc_lines.append(set_env_file_variable_command(default_environment))
    else:
        for i, line in enumerate(bashrc_lines):
            if SET_FILE_PATH_COMMAND in line:
                bashrc_lines[i] = set_env_file_variable_command(default_environment)

    if SOURCE_ENV_FILE_COMMAND not in bashrc_contents:
        bashrc_lines.append(SOURCE_ENV_FILE_COMMAND)

    with BASHRC_PATH.open("w") as bashrc_file:
        bashrc_file.writelines(bashrc_lines)


def set_env_file_variable_command(default_environment: Path) -> str:
    return f"{SET_FILE_PATH_COMMAND}{quote(str(default_environment))}\n"


def read_environments_json() -> Environments:
    with ENVIRONMENTS_OBJECT_PATH.open("r") as file:
        data = json.load(file)
        return data


def create_environment(
    # jenkins_account_information: dict[str, str],
    environment_name: str,
    secret_sources: dict[str, str],
    cyberark_token: str,
):
    try:
        cyberark_secrets = populate_secrets_from_cyber_ark(
            secret_sources, cyberark_token
        )
        all_environment_credentials = {
            **cyberark_secrets,
            # **jenkins_account_information,
        }
        write_environment_file(environment_name, all_environment_credentials)
    except Exception as e:
        logger.exception(e)


def populate_secrets_from_cyber_ark(
    secret_sources: dict[str, str], cyberark_token: str
) -> dict[str, str]:
    result: dict[str, str] = dict()
    for name, cyberark_credential_identifier in secret_sources.items():
        credential_request = urllib.request.Request(
            method="POST",
            url=f"https://pvwa.dartmouth.edu/passwordvault/api/accounts/{cyberark_credential_identifier}/password/retrieve",
            data=json.dumps({"reason": "Setting up development environment"}).encode(),
            headers={
                "Authorization": cyberark_token,
                "Content-Type": "application/json",
            },
        )
        response_body = send_request(credential_request)
        secret = response_body
        result[name] = secret

    return result


def write_environment_file(
    environment_name: str, all_environment_credentials: dict[str, str]
):
    template_file_contents = read_template_file(environment_name)
    populated_file_contents = template_file_contents
    for env_variable_name, secret in all_environment_credentials.items():
        populated_file_contents = populated_file_contents.replace(
            f"{env_variable_name}=REDACTED", f"{env_variable_name}={quote(secret)}"
        )
    environment_file = ENVIRONMENT_DESTINATION_DIRECTORY / f"{environment_name}.env"
    environment_file.write_text(populated_file_contents)


def read_template_file(environment_name: str) -> str:
    template_file = ENVIRONMENT_TEMPLATE_DIRECTORY / f"{environment_name}.env"
    return template_file.read_text()


def load_or_prompt_api_key() -> str:
    """Load API key from env.local if it exists, otherwise prompt user."""
    env_local_path = ENVIRONMENT_DESTINATION_DIRECTORY / "env.local"

    # Try to load from env.local
    if env_local_path.exists():
        try:
            with env_local_path.open("r") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("ANTHROPIC_API_KEY"):
                        api_key = line.split("=", 1)[1]
                        if api_key:
                            print(f"✓ Loaded ANTHROPIC_API_KEY from {env_local_path}")
                            return api_key
        except Exception as e:
            logger.warning(f"Failed to read env.local: {e}")

    # Fall back to prompting user
    api_key = getpass(
        "Enter your Claude API key (You can find this at https://chat.dartmouth.edu/): "
    )
    return api_key


def setup_claude(api_key: str):
    claude_dir = Path.home() / ".claude"
    claude_dir.mkdir(exist_ok=True)

    template_file = DEVCONTAINER_DIRECTORY / "claude.json"
    template_contents = template_file.read_text()

    populated_contents = template_contents.replace(
        '"ANTHROPIC_API_KEY": "sk-************"',
        f'"ANTHROPIC_API_KEY": "{quote(api_key)}"',
    )

    settings_file = claude_dir / "settings.json"
    settings_file.write_text(populated_contents)
    claude_install_command = "curl -fsSL https://claude.ai/install.sh | bash"
    subprocess.run(claude_install_command, shell=True)
    subprocess.run("claude --bare", shell=True)
    subprocess.run("quit", shell=True)


if __name__ == "__main__":
    main()
