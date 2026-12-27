ALIAS_MAP = {
    "AC": "Accepted",
    "WA": "Wrong Answer",
    "TLE": "Time Limit Exceeded",
    "MLE": "Memory Limit Exceeded",
    "OLE": "Output Limit Exceeded",
    "RE": "Runtime Error",
    "CE": "Compile Error",
    "SE": "System Error",
    "FE": "Format Error",
    "HKD": "Hacked",
}

VERDICT_ALIASES = {name: alias for alias, name in ALIAS_MAP.items()}
