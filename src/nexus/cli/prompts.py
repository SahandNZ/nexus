def ask(label, default=""):
    value = (
        input(label + (f" [{default}]" if default else "") + ": ").strip() or default
    )
    if not value:
        raise RuntimeError(label + " is required.")
    return value


def boolean(label, value, default, interactive):
    if value is not None or not interactive:
        return default if value is None else value
    answer = ask(label + " (yes/no)", "yes" if default else "no").lower()
    if answer not in ("y", "yes", "n", "no"):
        raise RuntimeError("Enter yes or no.")
    return answer in ("y", "yes")
