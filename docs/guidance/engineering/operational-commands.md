---
tags: [engineering, operational-commands]
---

# Operational commands

How an operational command guards its effects and how it is accepted. An
*operational command* is a command, build target, or script that an operator, a job,
or a deployment runs to change state outside a service's routine startup, such as a
backfill, a repair, an upgrade step, a deletion, a deployment, provisioning, seeding,
or publishing a release's artifacts, whether it ships with a service or not. It also
holds how a repository offers the commands another repository runs.

## An operational command changes nothing when run bare

An operational command causes side effects only when an explicit flag or parameter
asks for them (`--apply`, or for a build target a variable such as `APPLY=1`). Run bare, it
reports what it would do, or refuses, and changes nothing.

- A command that destroys data reports what it would destroy — how many records,
  which keys — before any flag makes it act.
- A command that needs an input to act safely, such as an expected count or a
  target, refuses without it rather than assume a default. A required parameter
  naming the target meets the rule, since without it the command refuses.

The invocation is the last guard: a mistyped job, a job definition copied from an
environment where the work is done, or a runner that drops or replaces the arguments
then costs a report, not data. A migration a deployment runs on every rollout is
routine and outside the rule: running it again changes nothing, and its check mode is
its preview ([Migrations](migrations.md#a-check-mode-previews)). A deployment's
harmless run is its check ([Deployment](deployment.md#a-deployment-checks-before-it-deploys-through-the-same-command)).

## An operational command is accepted on its own run's effects

An operational command is accepted end to end only on what the run under test did,
identified so it cannot be confused with what got there another way: the digests it
published, the records it wrote, the resources it created. A state reached another
way, by hand or by an earlier command, proves nothing about the command even where it
is identical, since what is under test is the command's action and its report of it.

## A repository offers its consumers commands, not internals

What another repository needs to run of this one, such as a check of an artifact or a
record, is offered as a command with a stable interface, never as a script path or a
module to import. A check a consumer runs needs no network and no credentials, so it
runs in the consumer's own build. Its verdict is its exit status: on success it prints
one line beginning `OK:`, and each refusal goes to standard error, naming what it
refused. The command's name, parameters and output are the interface, changed as any
published interface is ([Versioning](versioning.md)). A command that writes somewhere
takes its destination as parameters, such as a project and a location, never as the
name of a consumer's environment, so the producer holds no map of environments it
does not own.
