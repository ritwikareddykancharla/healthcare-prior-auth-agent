"""Shared pytest fixtures for the Healthcare Prior-Authorization Agent test suite."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.config import settings
from src.graph.hitl_store import HitlQueueStore
from src.graph.workflow import PriorAuthAgentWorkflow
from src.mcp_server.retrieval import HybridPolicyRetriever, NaiveVectorRetriever, PolicyRepository
from src.mcp_server.server import PriorAuthMCPServer
from src.models import PriorAuthCase


@pytest.fixture(scope="session")
def all_cases() -> list[PriorAuthCase]:
    raw = json.loads(settings.eval_suite_path.read_text(encoding="utf-8"))
    return [PriorAuthCase.model_validate(item) for item in raw]


@pytest.fixture(scope="session")
def cases_by_id(all_cases: list[PriorAuthCase]) -> dict[str, PriorAuthCase]:
    return {c.case_id: c for c in all_cases}


@pytest.fixture(scope="session")
def policy_repo() -> PolicyRepository:
    return PolicyRepository(settings.policies_path)


@pytest.fixture(scope="session")
def hybrid_retriever(policy_repo: PolicyRepository) -> HybridPolicyRetriever:
    return HybridPolicyRetriever(policy_repo)


@pytest.fixture(scope="session")
def naive_retriever(policy_repo: PolicyRepository) -> NaiveVectorRetriever:
    return NaiveVectorRetriever(policy_repo)


@pytest.fixture
def mcp_server() -> PriorAuthMCPServer:
    return PriorAuthMCPServer()


@pytest.fixture
def hitl_store(tmp_path: Path) -> HitlQueueStore:
    return HitlQueueStore(tmp_path / "test_hitl.sqlite3")


@pytest.fixture
def workflow(hitl_store: HitlQueueStore) -> PriorAuthAgentWorkflow:
    return PriorAuthAgentWorkflow(hitl_store=hitl_store)
