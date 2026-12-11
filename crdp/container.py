"""Composition root: builds every long-lived object once per process."""
from __future__ import annotations

from dataclasses import dataclass

from .config import CONFIG_DIR, QUESTIONNAIRE_DIR, Settings, load_settings
from .engine import QuestionnaireRepository, load_catalog
from .engine.models import ProjectType, Questionnaire
from .extensions import registry as extension_registry
from .logging_config import configure_logging, get_logger
from .services import (
    Repository,
    SubmissionService,
    Workflow,
    WorkflowService,
    build_repository,
    bus,
)
from .services.auth import LoginThrottle

log = get_logger("container")


@dataclass
class Container:
    settings: Settings
    repo: Repository
    questionnaires: QuestionnaireRepository
    project_types: list[ProjectType]
    catalog: dict
    workflow: Workflow
    submissions: SubmissionService
    workflow_service: WorkflowService
    login_throttle: LoginThrottle

    def client_questionnaire(self) -> Questionnaire:
        return self.questionnaires.get(self.catalog.get("client_information", "client_information_v1.yaml"))

    def project_type(self, key: str) -> ProjectType:
        for p in self.project_types:
            if p.key == key:
                return p
        raise KeyError(key)


def build_container(settings: Settings | None = None) -> Container:
    settings = settings or load_settings()
    configure_logging(settings.log_level)
    repo = build_repository(settings)
    qrepo = QuestionnaireRepository(QUESTIONNAIRE_DIR)
    project_types, catalog = load_catalog(QUESTIONNAIRE_DIR)
    workflow = Workflow(CONFIG_DIR / "workflow.yaml")
    extension_registry.attach(bus, repo)  # no-op in V1: no extensions registered
    log.info("CRDP ready: backend=%s, %d project types", repo.backend_name, len(project_types))
    return Container(
        settings=settings,
        repo=repo,
        questionnaires=qrepo,
        project_types=project_types,
        catalog=catalog,
        workflow=workflow,
        submissions=SubmissionService(repo, bus, settings),
        workflow_service=WorkflowService(workflow, repo, bus),
        login_throttle=LoginThrottle(settings.admin_max_failed_attempts, settings.admin_lockout_minutes),
    )
