"""Wire models of the compute family's mock mechanism.

Under the provisioning service's mock profile each compute adapter runs its
jobs through a mock built on the family's rule and gate mechanism, and has
that mechanism's rule and evaluate-job routes under a prefix of its own, so a
rule installed through one adapter never matches another adapter's jobs.

A job's parameters are the domain's, so a rule's ``match`` and an evaluated
job are opaque mappings here; only the rule's own fields and the dry run's
report are the family's.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class MockRuleCreate(BaseModel):
    """A when→then rule to install.

    A job matches when every ``match`` entry is present in its parameters with
    an equal value; an empty ``match`` matches every job. ``pause_before_result``
    holds a matching job until the rule is resumed. ``fail_with`` makes a
    matching job fail with that message and takes precedence over
    ``result_stdout``, which replaces the mock's default output. An empty
    ``rule_id`` is assigned by the service.

    ``failure_record``, beside ``fail_with``, is the record of the failed task
    the mocked run reports, in the form a real run's notification callback
    writes it (``host``, ``task``, ``msg``, ``tags``, ``module``, ``rc``,
    ``stdout``, ``stderr``, ``unreachable``, among others), so the failure is
    classified as a real run's would be. A failure with none is classified as
    a playbook that failed before any task.
    """

    model_config = ConfigDict(strict=True)

    rule_id: str = ""
    match: dict[str, Any] = Field(default_factory=dict)
    pause_before_result: bool = False
    result_stdout: str | None = None
    fail_with: str | None = None
    failure_record: dict[str, Any] | None = None


class MockRuleAdded(BaseModel):
    rule_id: str
    status: str = Field(description="'added'")


class MockRuleView(BaseModel):
    """An installed rule, as listed in evaluation order."""

    rule_id: str
    match: dict[str, Any]
    pause_before_result: bool
    fail_with: str | None = None
    #: Whether the rule's failure carries a task's record; the record itself
    #: is not returned.
    failure_record: bool = False
    #: Whether the rule replaces the mock's output; the output itself is not
    #: returned.
    result_stdout: bool
    #: Whether the rule's gate is closed.
    paused: bool
    #: Jobs held at the rule's gate now.
    waiting: int


class MockRuleDeleted(BaseModel):
    rule_id: str
    #: False when no such rule was installed.
    deleted: bool


class MockRuleResumed(BaseModel):
    rule_id: str
    resumed: bool


class MockJobEvaluation(BaseModel):
    """Whether a job would run, and which rule it would meet; nothing is created."""

    params_valid: bool
    host_exists: bool
    rule_matched: str | None = None
    would_pause: bool = False
    errors: list[str] = Field(default_factory=list)


__all__ = [
    "MockJobEvaluation",
    "MockRuleAdded",
    "MockRuleCreate",
    "MockRuleDeleted",
    "MockRuleResumed",
    "MockRuleView",
]
