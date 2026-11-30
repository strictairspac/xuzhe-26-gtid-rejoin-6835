class DrillError(Exception):
    status_code = 400
    detail = "Drill operation rejected"


class DrillNotFound(DrillError):
    status_code = 404
    detail = "Restore drill not found"


class DrillNumberTaken(DrillError):
    status_code = 409
    detail = "Drill number already registered"


class InstanceMismatch(DrillError):
    status_code = 409

    def __init__(self):
        self.detail = {"reason": "instance_mismatch"}
        super().__init__(str(self.detail))


class CopyConflict(DrillError):
    status_code = 409

    def __init__(self, kind: str, kept_checksum: str, rejected_checksum: str):
        self.kind = kind
        self.kept_checksum = kept_checksum
        self.rejected_checksum = rejected_checksum
        self.detail = {
            "reason": "copy_conflict",
            "kind": kind,
            "kept_checksum": kept_checksum,
            "rejected_checksum": rejected_checksum,
        }
        super().__init__(str(self.detail))


class DrillBlocked(DrillError):
    status_code = 409

    def __init__(self, status: str, reason: str):
        self.detail = {"reason": reason, "status": status}
        super().__init__(str(self.detail))
