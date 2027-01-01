import argparse
import getpass
import os
from pathlib import Path

from bicox_models.accounts import AccountError, USER_PLANS, create_account


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a BicoX account without exposing its password in command history.")
    parser.add_argument("--email", required=True)
    parser.add_argument("--role", choices=("user", "admin"), default="user")
    parser.add_argument("--plan", choices=USER_PLANS, default="free", help="Initial plan for user accounts (default: free).")
    args = parser.parse_args()

    first = getpass.getpass("Password (12+ characters): ")
    second = getpass.getpass("Confirm password: ")
    if first != second:
        parser.error("Passwords do not match.")

    try:
        account = create_account(
            Path(os.environ.get("BICOX_AUTH_DATABASE", "./training-data/accounts.sqlite3")).resolve(),
            args.email,
            first,
            args.role,
            plan=None if args.role == "admin" else args.plan,
        )
    except (AccountError, ValueError) as error:
        parser.error(str(error))
    if account["role"] == "admin":
        print(f"Created platform administrator account {account['email']} with unlimited generation credits.")
    else:
        print(f"Created {account['plan']} account {account['email']} with {account['credits']} monthly generation credits.")


if __name__ == "__main__":
    main()
