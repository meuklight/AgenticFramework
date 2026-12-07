"""A small, fixed A2UI v1 catalog: the application supplies review data, not executable UI code."""

import json

from .models import Run
from .workflow import REVIEW_STAGES

CATALOG_ID = "urn:ticketflow:review:1"


def surface(run: Run, stage: str):
    artifact = run.artifacts.get(stage)
    if artifact is None:
        return []
    can_approve = run.stage == stage and run.status == "review" and stage in REVIEW_STAGES
    label = {
        "requirements": "Approve requirements & subtasks",
        "tests": "Approve test cases",
        "plan": "Approve plan & start implementation",
    }.get(stage, "")
    return [
        {
            "version": "1.0",
            "createSurface": {
                "surfaceId": f"review-{run.id}-{stage}-{run.revision}",
                "catalogId": CATALOG_ID,
                "dataModel": {"document": json.dumps(artifact.content)},
                "components": [
                    {
                        "id": "root",
                        "component": "ReviewDocument",
                        "stage": stage,
                        "payload": {"@path": "/document"},
                        "version": artifact.version,
                        "revision": run.revision,
                        "canApprove": can_approve,
                        "approvalLabel": label,
                    }
                ],
            },
        }
    ]
