CURRENT = "919e99c1-6ced-4c22-bd12-0b4d88547ef6"
PREVIOUS = "1eeecc87-38fc-4ae0-bfda-a7cec30c8303"

SAMPLE = {
    "handoff": "LABEL-LEDGER-1129",
    "source": {
        "node": "LABEL-PRIMARY",
        "executed": f"{CURRENT.upper()}:41-160:159-500,{PREVIOUS}:1-16,{CURRENT}:1-40",
        "purged": f"{CURRENT}:1-220,{PREVIOUS}:1-16",
    },
    "replica": {"node": "LABEL-REPLICA-3", "executed": f"{CURRENT}:1-410:431-480,{PREVIOUS}:1-16"},
    "donors": [
        {"node": "LABEL-ARCHIVE", "executed": f"{CURRENT}:1-500,{PREVIOUS}:1-16", "purged": f"{CURRENT}:1-100"},
    ],
}
