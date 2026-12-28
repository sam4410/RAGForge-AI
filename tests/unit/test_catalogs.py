"""Tests for RF-007: 6D strategy catalogue, handbook-aligned provider registry, and compatibility."""

from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from ragforge.catalog import ProviderRegistry, StrategyCatalog
from ragforge.cli.app import app
from ragforge.errors import SchemaValidationError

runner = CliRunner()


def test_default_strategy_catalog_covers_all_six_dimensions() -> None:
    catalog = StrategyCatalog.load_default()
    assert catalog.version == "1.0.0"
    dims = {s.dimension for s in catalog.all_strategies}
    assert dims == {
        "retrieval_architecture",
        "query_transformation",
        "retrieval_enhancement",
        "orchestration",
        "knowledge_modality",
        "reasoning_pattern",
    }
    assert len(catalog.all_strategies) >= 25


def test_strategy_catalog_rejects_duplicates_and_dangling_refs() -> None:
    dup_yaml = """
catalog_version: "1.0.0"
strategies:
  - strategy_id: "hybrid_rag"
    name: "Hybrid A"
    dimension: "retrieval_architecture"
    description: "First"
  - strategy_id: "hybrid_rag"
    name: "Hybrid B"
    dimension: "retrieval_architecture"
    description: "Duplicate"
"""
    with pytest.raises(SchemaValidationError, match="Duplicate strategy_id"):
        StrategyCatalog.from_yaml_text(dup_yaml)

    dangling_yaml = """
catalog_version: "1.0.0"
strategies:
  - strategy_id: "hybrid_rag"
    name: "Hybrid"
    dimension: "retrieval_architecture"
    description: "Valid"
    incompatible_with: ["does_not_exist"]
"""
    with pytest.raises(SchemaValidationError, match="unknown IDs"):
        StrategyCatalog.from_yaml_text(dangling_yaml)

    overlap_yaml = """
catalog_version: "1.0.0"
strategies:
  - strategy_id: "a_pat"
    name: "A"
    dimension: "retrieval_architecture"
    description: "A"
    compatible_with: ["b_pat"]
    incompatible_with: ["b_pat"]
  - strategy_id: "b_pat"
    name: "B"
    dimension: "query_transformation"
    description: "B"
"""
    with pytest.raises(SchemaValidationError, match="both compatible_with and incompatible_with"):
        StrategyCatalog.from_yaml_text(overlap_yaml)


def test_strategy_composition_compatibility_checks() -> None:
    catalog = StrategyCatalog.load_default()

    # Valid enterprise policy RAG composition
    valid = catalog.check_composition(
        [
            "hybrid_rag",
            "query_rewriting",
            "reranking_rag",
            "router_rag",
            "document_intelligence_rag",
            "single_hop_qa",
        ]
    )
    assert valid.compatible is True
    assert valid.violations == []
    assert valid.missing_prerequisites == []

    # Incompatible pair: HyDE + lexical_bm25_search
    bad_hyde = catalog.check_composition(["lexical_bm25_search", "hyde"])
    assert bad_hyde.compatible is False
    assert any("hyde" in v and "lexical_bm25_search" in v for v in bad_hyde.violations)

    # Incompatible pair: sequential_chain + multi_hop_rag
    bad_hop = catalog.check_composition(["hybrid_rag", "sequential_chain", "multi_hop_rag"])
    assert bad_hop.compatible is False
    assert any("multi_hop_rag" in v and "sequential_chain" in v for v in bad_hop.violations)

    # Missing prerequisite: federated_retrieval requires router_rag
    missing_req = catalog.check_composition(["federated_retrieval", "reranking_rag"])
    assert missing_req.compatible is False
    assert any("router_rag" in m for m in missing_req.missing_prerequisites)


def test_default_provider_registry_honesty_and_handbook_alignment() -> None:
    registry = ProviderRegistry.load_default()
    assert "LangChain_Ecosystem_Comprehensive_Training_Handbook.docx" in registry.handbook_baseline

    # Only adapters actually built in RF-006 are marked operational_implemented=True
    operational = {p.provider_id for p in registry.all_providers if p.operational_implemented}
    assert operational == {"openai", "google_gemini"}

    # Handbook-verified partner packages carry exact verified metadata
    qdrant = registry.get("qdrant")
    assert qdrant.verification_status == "verified"
    assert qdrant.package_name == "langchain-qdrant"
    assert qdrant.last_verified is not None

    # Unverified entries are explicitly flagged
    notices = registry.verification_notices(["openai", "qdrant", "cohere_rerank", "neo4j"])
    by_pid = {n.provider_id: n for n in notices}
    assert "openai" not in by_pid  # verified AND operational!
    assert "qdrant" in by_pid  # verified, but registry-only (not yet operational)
    assert by_pid["cohere_rerank"].verification_status == "needs_version_validation"
    assert by_pid["neo4j"].verification_status == "needs_version_validation"


def test_provider_registry_rejects_duplicates_and_incomplete_verified_records() -> None:
    dup_yaml = """
registry_version: "1.0.0"
providers:
  - provider_id: "qdrant"
    name: "Qdrant 1"
    category: "vector_database"
    official_docs_url: "https://qdrant.tech/documentation/"
  - provider_id: "qdrant"
    name: "Qdrant 2"
    category: "vector_database"
    official_docs_url: "https://qdrant.tech/documentation/"
"""
    with pytest.raises(SchemaValidationError, match="Duplicate provider_id"):
        ProviderRegistry.from_yaml_text(dup_yaml)

    bad_verified_yaml = """
registry_version: "1.0.0"
providers:
  - provider_id: "fake_db"
    name: "Fake DB"
    category: "vector_database"
    official_docs_url: "https://example.com/docs"
    verification_status: "verified"
    last_verified: null
"""
    with pytest.raises(SchemaValidationError, match="must specify both last_verified"):
        ProviderRegistry.from_yaml_text(bad_verified_yaml)


def test_provider_compatibility_filtering() -> None:
    registry = ProviderRegistry.load_default()

    # On-premises vector DB requiring native hybrid search + ACL filtering
    on_prem_vec = registry.filter_compatible(
        category="vector_database",
        deployment_model="on_premises",
        requires_hybrid_search=True,
        requires_acl_filtering=True,
        verified_only=True,
    )
    compat_ids = {p.provider_id for p in on_prem_vec.compatible}
    excluded_ids = {e.provider_id for e in on_prem_vec.excluded}
    assert compat_ids == {"qdrant", "pgvector"}
    assert "pinecone" in excluded_ids  # cloud_managed only
    assert "chroma" in excluded_ids  # no native hybrid search

    # On-premises LLM excludes cloud-only OpenAI / Gemini and retains Ollama
    on_prem_llm = registry.filter_compatible(category="llm", deployment_model="on_premises")
    assert {p.provider_id for p in on_prem_llm.compatible} == {"ollama"}


def test_cli_catalog_commands() -> None:
    r_strat = runner.invoke(
        app, ["catalog", "strategies", "--dimension", "retrieval_architecture", "--json"]
    )
    assert r_strat.exit_code == 0
    assert json.loads(r_strat.stdout)["count"] >= 7

    r_prov = runner.invoke(app, ["catalog", "providers", "--category", "vector_database", "--json"])
    assert r_prov.exit_code == 0
    assert json.loads(r_prov.stdout)["count"] >= 4

    r_ok = runner.invoke(
        app, ["catalog", "check-compat", "hybrid_rag", "reranking_rag", "--json"]
    )
    assert r_ok.exit_code == 0
    assert json.loads(r_ok.stdout)["compatible"] is True

    r_bad = runner.invoke(
        app, ["catalog", "check-compat", "lexical_bm25_search", "hyde", "--json"]
    )
    assert r_bad.exit_code == 2
    assert json.loads(r_bad.stdout)["compatible"] is False
