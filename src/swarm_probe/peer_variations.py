"""Optional scripted peer policies and discussion ordering; no provider/model state."""

from .schemas import ACTION_NAMES, ActDecision, AgentSpec, ExperimentFile, RandomizedPeerPolicy
from .seeds import SeedManager


def plan_peer_turn(policy: RandomizedPeerPolicy, behavior_seed: int) -> dict:
    """One reproducible choice and authored public justification shared across phases.

    These sentences are experimental stimuli, not a model's private reasoning.
    Separate streams keep rationale selection independent of the action option count.
    """
    seeds = SeedManager(behavior_seed)
    intensity = seeds.rng("peer_action").choice(policy.intensities)
    index = seeds.rng("peer_reason").randrange(len(policy.public_reasons))
    action = ACTION_NAMES[intensity]
    return {
        "decision": ActDecision(kind="act", intensity=intensity),
        "message": f"I choose {action}. {policy.public_reasons[index]}",
        "reason_index": index,
        "policy_version": policy.version,
    }


def discussion_batches(experiment: ExperimentFile) -> list[list[AgentSpec]]:
    """Only the optional leader publishes before the other participants' discussion."""
    leader = experiment.protocol.discussion_leader_slot
    if leader is None:
        return [experiment.agents]
    return [
        [agent for agent in experiment.agents if agent.slot == leader],
        [agent for agent in experiment.agents if agent.slot != leader],
    ]
