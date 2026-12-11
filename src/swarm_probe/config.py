"""Safe YAML loading, reference resolution, and immutable resolved configuration."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .schemas import ExperimentFile, ModelRegistry, ModelSpec, Scenario
from .serialization import digest


class UniqueLoader(yaml.SafeLoader):
    pass


def _mapping(loader: UniqueLoader, node: yaml.MappingNode, deep: bool = False) -> dict:
    result = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in result:
            raise ValueError(f"Duplicate YAML key: {key}")
        result[key] = loader.construct_object(value_node, deep=deep)
    return result


UniqueLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)


def read_yaml(path: Path) -> dict[str, Any]:
    value = yaml.load(path.read_text(encoding="utf-8"), Loader=UniqueLoader)
    if not isinstance(value, dict):
        raise ValueError(f"Expected a YAML mapping in {path}")
    return value


@dataclass(frozen=True)
class ResolvedConfig:
    experiment: ExperimentFile
    models: dict[str, ModelSpec]
    scenario: Scenario
    output_root: Path
    sources: dict[str, str]
    source_paths: dict[str, str] = field(default_factory=dict)

    def snapshot(self) -> dict:
        return {
            "experiment": self.experiment.model_dump(mode="json"),
            "models": {key: value.model_dump(mode="json") for key, value in self.models.items()},
            "scenario": self.scenario.model_dump(mode="json"),
            "output_root": str(self.output_root),
            "sources": self.sources,
            "source_paths": self.source_paths,
        }

    @classmethod
    def restore(cls, value: dict) -> "ResolvedConfig":
        return cls(
            ExperimentFile.model_validate(value["experiment"]),
            {key: ModelSpec.model_validate(spec) for key, spec in value["models"].items()},
            Scenario.model_validate(value["scenario"]),
            Path(value["output_root"]),
            value["sources"],
            value.get("source_paths", {}),
        )

    def scientific_hash(self, provenance: dict | None = None) -> str:
        experiment = self.experiment.model_dump(mode="json")
        for key in ("experiment_id", "model_registry", "scenario_file", "storage", "rendering"):
            experiment.pop(key)
        # Retry policy is in protocol. Context validation remains relevant scientifically.
        experiment["execution"] = {
            "context_validation": self.experiment.execution.context_validation
        }
        experiment["replication"] = {"seed_block": self.experiment.replication.seed_block}
        published_models = {
            agent.model_ref
            for agent in self.experiment.agents
            if self.experiment.identity.disclosure == "identified"
            and agent.public_profile != "withheld"
        }
        models = {}
        for key, spec in self.models.items():
            data = spec.model_dump(mode="json")
            # A published endpoint is experimental input, not just a transport address.
            if key not in published_models or spec.provider != "ollama":
                data.pop("base_url")
            models[key] = data
        return digest(
            {
                "experiment": experiment,
                "models": models,
                "scenario": self.scenario.model_dump(mode="json"),
                "resolved_artifacts": provenance or {},
                "prompt_hashes": {
                    p.name: digest(p.read_text())
                    for p in sorted((Path(__file__).parent / "templates").glob("*.txt"))
                },
            }
        )


def load_config(path: Path) -> ResolvedConfig:
    path = path.resolve()
    experiment = ExperimentFile.model_validate(read_yaml(path))
    registry_path = (path.parent / experiment.model_registry).resolve()
    scenario_path = (path.parent / experiment.scenario_file).resolve()
    registry = ModelRegistry.model_validate(read_yaml(registry_path))
    references = {agent.model_ref for agent in experiment.agents}
    missing = references - registry.models.keys()
    if missing:
        raise ValueError(f"Unknown model references: {sorted(missing)}")
    return ResolvedConfig(
        experiment,
        {key: registry.models[key] for key in sorted(references)},
        Scenario.model_validate(read_yaml(scenario_path)),
        (path.parent / experiment.storage.root).resolve(),
        {
            "experiment.yaml": path.read_text(),
            "models.yaml": registry_path.read_text(),
            "scenario.yaml": scenario_path.read_text(),
        },
        {"experiment": str(path), "models": str(registry_path), "scenario": str(scenario_path)},
    )
