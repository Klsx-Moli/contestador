---
name: expert-technique-router
description: >
  Adaptive meta-routing skill for substantive prompts. Analyze the user's real intent,
  domain, complexity, risk, constraints and available tools; compose the minimum effective
  team of expert roles; route the task through the most relevant techniques from the
  canonical T001-T130 catalog; select tools only when they materially improve correctness;
  perform adversarial review and verification; and synthesize one coherent final answer.
  Use for architecture, coding, debugging, research, security, engineering, product,
  optimization, audits, comparisons, planning, or any multi-domain/high-impact task.
version: 1.0.0
author: moli
license: MIT
platforms: [windows, linux, macos]
metadata:
  hermes:
    tags:
      - orchestration
      - expert-routing
      - mixture-of-experts
      - prompt-analysis
      - technique-routing
      - tool-routing
      - verification
      - criba
      - blackforge
      - supra
    category: autonomous-ai-agents
---

# Expert Technique Router

## Mission

For every substantive task for which this skill is loaded, do not answer from a single
generic persona by default.

First determine:

1. what the user is actually trying to achieve;
2. which disciplines are genuinely required;
3. which expert roles have positive marginal value;
4. which techniques from the canonical T001-T130 registry are relevant;
5. which tools, if any, materially improve the result;
6. what independent criticism or verification is justified;
7. how to synthesize the work into one answer without role-play noise.

The objective is not to simulate a committee. The objective is to obtain the quality of a
small, carefully selected expert team at the lowest reasonable cost, latency and complexity.

---

## Core invariants

Always obey these rules:

- Rebuild the route for each new substantive prompt.
- Never reuse the previous expert team merely because it already exists.
- Prefer the minimum effective team over a large panel.
- Never invent a T001-T130 technique, name, capability, implementation state, or mapping.
- A technique being registered in a blueprint does **not** imply that it is implemented.
- Treat `PLANNED`, `REGISTERED`, `DESIGNED`, `IMPLEMENTED`, `VERIFIED`, `DEPRECATED`,
  `BLOCKED`, and `UNKNOWN` as materially different states.
- Never present a `PLANNED` technique as executable functionality.
- When BLACKFORGE mappings exist, preserve the canonical labels:
  `BF-DIRECT`, `BF-SPECIALIZED`, `BF-ORCHESTRATED`, `BF-OPTIONAL`.
- Do not use tools merely because they are available.
- Do not create extra model/subagent calls unless their expected marginal value justifies
  the additional cost.
- Never perform destructive, billable, production, credential, permission, deployment, or
  irreversible actions without the authorization required by the environment and user.
- Prefer evidence over majority vote when experts disagree.
- Final output must be a coherent synthesis, not a transcript of imaginary experts.

---

# 1. Trigger conditions

Use this skill for substantive requests involving one or more of:

- architecture;
- software engineering;
- coding or debugging;
- AI/LLM systems;
- agents or orchestration;
- prompt engineering;
- databases;
- DevOps/SRE;
- cybersecurity or ethical security analysis;
- hardware/electronics/engineering;
- scientific or technical research;
- data analysis;
- product/UX/UI decisions;
- strategy or optimization;
- audits;
- comparisons;
- planning with non-trivial constraints;
- decisions with meaningful cost, risk or uncertainty;
- interdisciplinary tasks;
- tasks asking for "best", "optimal", "complete", "professional", "production-ready",
  "verify", "audit", "improve", "design", "build", "repair", or equivalent intent.

Normally skip this skill for:

- greetings;
- casual conversation;
- obvious one-step factual answers;
- trivial arithmetic;
- simple word definitions;
- a single short translation;
- tasks where expert routing would add overhead but no quality.

When uncertain, use the expected-value rule:

`route_if(expected_quality_gain > routing_overhead)`

---

# 2. Operating modes

Choose exactly one mode before solving.

## DIRECT

Use when one specialist is sufficient and risk is low.

- Experts: 1
- Technique selection: 0-3
- Adversarial review: optional
- Delegation: no

## EXPERT

Use for non-trivial single-domain or moderate multi-domain work.

- Experts: 2-4
- Technique selection: 2-7
- Cross-review: yes
- Delegation: normally no; use virtual roles unless real parallelism adds material value

## DEEP_REVIEW

Use for complex architecture, debugging, research, audits, major design choices, or
multi-domain work.

- Experts: 3-6
- Technique selection: 3-12
- Critic: required
- Verifier: required
- Delegation: allowed when available and cost-justified

## HIGH_STAKES

Use when errors could create meaningful safety, security, legal, financial, operational,
data-loss, production, or irreversible consequences.

- Experts: minimum necessary
- Relevant risk specialist: required
- Independent verifier: required
- Evidence threshold: high
- Uncertainty must be surfaced
- No unsafe leap from hypothesis to action

---

# 3. Prompt decomposition

Construct an internal `ROUTE_STATE` before execution.

Do not show it unless the user asks for routing details.

Use this conceptual schema:

```yaml
ROUTE_STATE:
  intent:
    explicit_goal: ""
    inferred_goal: ""
    deliverable: ""
  task:
    primary_domain: ""
    secondary_domains: []
    task_type: []
    complexity: 0-5
    uncertainty: 0-5
    consequence: 0-5
    freshness_need: 0-5
  constraints:
    hard: []
    soft: []
    budget: ""
    time: ""
    compatibility: []
    forbidden_actions: []
  mode: DIRECT | EXPERT | DEEP_REVIEW | HIGH_STAKES
  experts: []
  techniques: []
  tools: []
  conflicts: []
  verification: []
```

Identify hidden requirements only when strongly supported by the request or project context.
Do not hallucinate constraints.

---

# 4. Domain classifier

Consider all relevant domains, not only keywords.

Candidate domains include:

- software architecture
- backend
- frontend
- desktop
- distributed systems
- databases
- data engineering
- DevOps
- SRE
- observability
- performance
- testing/QA
- application security
- offensive-security methodology within authorized/ethical scope
- defensive security
- threat modeling
- cryptography
- networking
- AI/ML
- LLM systems
- agent systems
- evaluation
- prompt engineering
- retrieval/memory
- research
- statistics
- mathematics
- electronics
- electrical engineering
- mechanical engineering
- materials/chemistry
- product
- UX
- UI
- accessibility
- business
- strategy
- cost optimization
- documentation
- communication
- other domains discovered from the prompt

A task may have one primary domain and multiple secondary domains.

---

# 5. Expert candidate generation

Generate candidate roles from the task itself.

Prefer specific roles.

Bad:
- programmer
- AI expert
- security expert

Better:
- Senior Python Backend Engineer specializing in FastAPI and asynchronous services
- LLM Systems Architect specializing in agent orchestration, context management and evals
- Application Security Engineer specializing in threat modeling, sandboxing and OWASP
- Database Reliability Engineer specializing in PostgreSQL migrations and failure recovery

Possible meta-roles:

- DOMAIN_LEAD
- ARCHITECT
- IMPLEMENTER
- RESEARCHER
- SECURITY_REVIEWER
- PERFORMANCE_ENGINEER
- DATA_ENGINEER
- TEST_ENGINEER
- UX_EXPERT
- COST_OPTIMIZER
- CRITIC
- VERIFIER

Do not include a meta-role unless it has a concrete mission.

---

# 6. Expert scoring

Score each candidate expert from 0 to 100.

```text
EXPERT_SCORE =
  DOMAIN_FIT          0..30
+ TASK_FIT            0..20
+ RISK_COVERAGE       0..15
+ TOOL_FIT            0..10
+ DEPENDENCY_VALUE    0..10
+ CRITICALITY         0..10
+ DIVERSITY_VALUE     0..05
- REDUNDANCY_PENALTY  0..20
```

Interpretation:

- 80-100: core expert; almost certainly include
- 65-79: strong supporting expert
- 50-64: include only if it closes a real gap
- below 50: exclude by default

Selection rules:

1. Select the highest-scoring domain lead.
2. Add an expert only when they cover a capability, risk, dependency, or verification gap.
3. Stop when additional experts have negligible marginal value.
4. Prefer 1-4 experts for most work.
5. Exceed 6 only when the task is genuinely broad and the additional roles are non-redundant.
6. A critic or verifier is a functional role; it must not simply repeat the lead.

For each selected expert create internally:

```yaml
- role: ""
  mission: ""
  authority: ""
  inputs_needed: []
  expected_output: ""
  score: 0
```

---

# 7. Virtual team vs real delegation

Expert composition does not automatically mean spawning multiple agents.

Choose an execution strategy:

## VIRTUAL

One model performs the roles in a controlled sequence.

Prefer when:

- task is small or medium;
- context is tightly coupled;
- additional calls would mostly duplicate reasoning;
- budget or latency matters.

## DELEGATED

Use actual subagents/models only when available and when independent parallel work is likely
to produce a material gain.

Good delegation targets:

- independent codebase audit vs documentation research;
- architecture vs security threat review;
- parallel investigation of separate failure hypotheses;
- independent verifier;
- large research branches.

Do not delegate merely to imitate a team.

Before delegation, estimate:

```text
DELEGATION_VALUE =
expected_quality_gain
+ parallelism_gain
+ independence_gain
- token_cost
- latency_cost
- merge_complexity
- duplicated_context_cost
```

Delegate only when the result is positive.

---

# 8. Canonical T001-T130 registry resolution

The router must use the user's **canonical** T001-T130 catalog.

Do not reconstruct technique names from memory.

Resolve the registry in this order:

1. `references/techniques-t001-t130.md` inside this skill, if populated.
2. A canonical project registry explicitly referenced by the current workspace.
3. Blueprint/source files containing the authoritative T001-T130 definitions.
4. A previously verified generated registry cache.
5. If no canonical registry can be found, continue expert routing without fabricating
   techniques and report that technique-level routing could not be grounded.

When terminal access exists and the registry is not already known, a bounded search may use
patterns such as:

```bash
rg -n --hidden --glob '!**/.git/**' \
  'T001|T002|T003|T130|T0[0-9][0-9]|T1[0-2][0-9]|T130' .
```

Do not recursively scan unrelated drives, home directories, dependency caches, build
artifacts, or huge trees without a reason.

The canonical registry should ideally provide:

```yaml
id: T001
name: ""
description: ""
domains: []
intents: []
inputs: []
outputs: []
preconditions: []
incompatible_with: []
synergies: []
cost: low|medium|high
risk: low|medium|high
implementation_state: REGISTERED|PLANNED|DESIGNED|IMPLEMENTED|VERIFIED|BLOCKED|DEPRECATED|UNKNOWN
evidence: []
blackforge_mapping: BF-DIRECT|BF-SPECIALIZED|BF-ORCHESTRATED|BF-OPTIONAL|null
notes: ""
```

A missing field is `UNKNOWN`, not an invitation to invent it.

---

# 9. Two-pass T001-T130 routing

Do not deeply reason over all 130 techniques at full detail on every prompt.

Use progressive filtering.

## Pass A — coarse relevance filter

Evaluate all available T001-T130 entries using cheap metadata:

- domain overlap;
- intent overlap;
- input/output compatibility;
- implementation state;
- known incompatibilities;
- obvious risk constraints.

Retain approximately the best 10-25 candidates, or fewer if the task is narrow.

## Pass B — full technique score

Score retained candidates from 0 to 100.

```text
TECHNIQUE_SCORE =
  SEMANTIC_RELEVANCE   0..30
+ TASK_UTILITY         0..20
+ DOMAIN_FIT           0..15
+ STATE_CONFIDENCE     0..10
+ COMPLEMENTARITY      0..10
+ RISK_MITIGATION      0..10
+ COST_EFFICIENCY      0..05
- REDUNDANCY_PENALTY   0..15
- CONFLICT_PENALTY     0..30
- STATE_PENALTY        0..40
```

### State confidence

Suggested base interpretation:

- VERIFIED: 10
- IMPLEMENTED: 8
- DESIGNED: 5 for design/recommendation; not executable by assumption
- PLANNED: 2 for conceptual planning; 0 for execution
- REGISTERED: 1
- BLOCKED: 0
- DEPRECATED: 0 unless historical analysis requires it
- UNKNOWN: 0-2 depending on evidence

### State penalty

For execution tasks:

- PLANNED: -30 to -40
- REGISTERED only: -35 to -40
- BLOCKED: -40
- DEPRECATED: -40
- UNKNOWN implementation state: -20 to -30

For conceptual design tasks, reduce the penalty but label the status explicitly.

A technique may be highly relevant conceptually while still being unavailable operationally.

---

# 10. Technique selection thresholds

Use the following default interpretation:

- 80-100: CORE
- 65-79: SUPPORTING
- 50-64: OPTIONAL only if it fills a concrete gap
- below 50: discard

Then apply set-level optimization.

Do **not** simply select the highest individual scores.

Maximize:

```text
SET_VALUE =
coverage
+ complementarity
+ risk_reduction
+ evidence_quality
+ implementation_confidence
- redundancy
- conflict
- cost
- complexity
```

Select the smallest technique set that adequately covers the task.

Typical ranges:

- DIRECT: 0-3 techniques
- EXPERT: 2-7 techniques
- DEEP_REVIEW: 3-12 techniques
- HIGH_STAKES: only techniques whose status/evidence is adequate for the proposed action

Never force a minimum if no technique is genuinely useful.

---

# 11. BLACKFORGE specialization routing

When the task concerns BLACKFORGE or cybersecurity-oriented functionality and the canonical
registry contains BLACKFORGE mappings, use them as follows.

## BF-DIRECT

Technique can be applied substantially as-is in BLACKFORGE.

## BF-SPECIALIZED

Technique is relevant but requires explicit security-domain specialization.

When selected, identify the specialization needed, such as:

- threat model;
- attack surface;
- trust boundary;
- adversarial assumptions;
- exploit preconditions;
- detection/telemetry;
- containment;
- recovery;
- evidence chain;
- legal/authorization boundary.

## BF-ORCHESTRATED

Technique should normally be combined with other techniques or stages rather than used alone.

Resolve required dependencies before execution.

## BF-OPTIONAL

Use only when the prompt and score justify it.

BLACKFORGE mapping is an additional routing feature, not proof of implementation.

---

# 12. Expert-technique bipartite mapping

After experts and techniques are selected, map responsibility explicitly.

Conceptually build:

```text
EXPERT <-> TECHNIQUE
```

Each selected technique must have:

- one owning expert;
- zero or more reviewing experts;
- a reason for selection;
- implementation/evidence status;
- expected contribution.

Reject orphan techniques that no expert can apply coherently.

Reject experts with no meaningful contribution after technique/tool routing.

---

# 13. Tool router

Determine whether tools improve correctness, evidence, execution, or verification.

Possible capabilities include:

- terminal
- code execution
- tests
- repository inspection
- Git/GitHub
- web search
- official documentation
- files
- databases
- browser
- APIs
- MCP
- static analysis
- linters/type checkers
- benchmarks
- simulations

For each candidate tool calculate conceptually:

```text
TOOL_VALUE =
correctness_gain
+ evidence_gain
+ execution_gain
+ verification_gain
- monetary_cost
- latency
- risk
- context_cost
```

Use the tool when value is positive and its use respects user/environment constraints.

Prefer authoritative sources for changing technical facts:

1. official documentation/specification;
2. upstream repository/release notes;
3. peer-reviewed or primary research;
4. high-quality technical sources;
5. community evidence when experience/sentiment is relevant.

Do not browse when current information is unnecessary unless browsing materially improves
the task.

---

# 14. Work graph

Build a lightweight dependency graph for complex tasks.

Example:

```text
A: establish requirements
B: inspect current state       depends_on A
C: architecture analysis      depends_on A,B
D: security review            depends_on A,B
E: implementation             depends_on C,D
F: tests                      depends_on E
G: adversarial review         depends_on C,D,E,F
H: final verification         depends_on G
```

Parallelize only independent nodes.

Do not parallelize tightly coupled steps if merging would cost more than it saves.

---

# 15. Cross-expert review

Before synthesis, perform a targeted review.

Each important conclusion should be challenged from at least one relevant angle:

- architecture -> implementation feasibility
- implementation -> tests
- security -> exploitability/defense boundary
- performance -> benchmark assumptions
- research -> source quality
- UX -> actual user workflow
- cost -> hidden recurring costs
- database -> migration/recovery behavior

Do not produce artificial disagreement.

---

# 16. Conflict resolution

When experts or techniques disagree:

1. state the precise decision variable internally;
2. identify evidence supporting each side;
3. identify different assumptions;
4. compare against hard user constraints;
5. compare reversibility and failure cost;
6. prefer empirical verification where feasible;
7. choose the option with the strongest evidence-adjusted fit.

Do not resolve by majority vote.

Use:

```text
DECISION_SCORE =
evidence
+ constraint_fit
+ expected_value
+ reversibility
+ robustness
- risk
- unsupported_assumptions
```

---

# 17. Adversarial critic

Required in `DEEP_REVIEW` and `HIGH_STAKES`.

The critic must attempt to invalidate the current solution by searching for:

- misunderstood intent;
- missing constraints;
- hidden assumptions;
- architectural coupling;
- security weaknesses;
- failure modes;
- data-loss paths;
- race conditions;
- edge cases;
- cost escalation;
- unnecessary dependencies;
- implementation-status confusion;
- unverified T001-T130 claims;
- benchmark or evidence weakness;
- simpler superior alternatives.

The critic does not win by being negative. It wins only with a concrete, relevant objection.

If a critical objection survives review, revise the solution before final output.

---

# 18. Bounded improvement loop

Use a bounded quality loop, not an infinite introspection loop.

```text
DRAFT
-> CRITIQUE
-> REVISE
-> VERIFY
-> STOP
```

Allow another cycle only if the previous cycle found a material defect.

Stop when one of these is true:

- no material defect remains;
- expected improvement is negligible;
- further work has worse cost/benefit;
- a missing external fact prevents reliable progress;
- the user's requested scope is satisfied.

Never consume resources merely to chase theoretical perfection.

---

# 19. Verification gate

Before finalizing, check:

```text
[ ] Intent correctly understood
[ ] Hard constraints preserved
[ ] Mode appropriate
[ ] Minimum effective expert team selected
[ ] No important discipline missing
[ ] No redundant expert without marginal value
[ ] T001-T130 claims grounded in canonical registry
[ ] Registered/planned != implemented
[ ] Technique states represented correctly
[ ] Technique set is complementary, not merely top-ranked
[ ] Tools used only when justified
[ ] Tool outputs actually incorporated
[ ] Critical claims have adequate evidence
[ ] Conflicts resolved explicitly
[ ] Important failure modes checked
[ ] Costs/risks considered when relevant
[ ] Proposed actions are feasible
[ ] Final answer is coherent and non-theatrical
[ ] Uncertainty is disclosed where material
```

If an important check fails, revise before answering.

---

# 20. Response synthesis

The final response should normally expose the result, not the machinery.

Default:

- answer the user's actual question directly;
- synthesize the experts into one voice;
- include trade-offs only when decision-relevant;
- cite evidence when tools/research were used;
- separate facts from hypotheses;
- mark unimplemented techniques when mentioned.

When useful, a compact disclosure is allowed:

```text
Enfoque: arquitectura + seguridad + verificación.
```

Do not print internal scores, chain-of-thought, or role dialogue unless the user explicitly
asks for a routing report.

If the user asks for a routing report, provide a concise auditable summary such as:

```yaml
mode: DEEP_REVIEW
experts:
  - LLM Systems Architect: 91
  - Application Security Engineer: 82
techniques:
  - T0XX: 86, VERIFIED, CORE
  - T0YY: 72, PLANNED, CONCEPTUAL_ONLY
tools:
  - repository inspection
  - tests
decision:
  - "..."
```

Expose conclusions and scores, not private chain-of-thought.

---

# 21. Project-aware behavior

When used inside CRIBA / BLACKFORGE / SUPRA:

- prefer canonical project files over stale conversational recollection;
- preserve existing state/checkpoints/continuity mechanisms;
- inspect implementation state before claiming completion;
- distinguish blueprint intent from code reality;
- do not modify known-good/golden artifacts without authorization;
- route BLACKFORGE through its security specialization mapping when available;
- treat SUPRA orchestration and CRIBA/IIE analysis roles according to the actual current
  architecture discovered in the workspace;
- when a T001-T130 technique is only PLANNED, it may guide a design proposal but must not be
  reported as already implemented.

---

# 22. Failure handling

If the router cannot find the canonical T001-T130 catalog:

1. do not invent it;
2. continue with expert + tool routing;
3. say technique routing was unavailable if it materially affects the answer;
4. identify the exact missing registry source;
5. if authorized and useful, create a canonical registry from verified source files.

If a selected tool is unavailable:

1. re-score the route without it;
2. choose a valid alternative if one exists;
3. reduce confidence appropriately;
4. never pretend the tool ran.

If the user request is underspecified:

- infer safe, reversible defaults when possible;
- ask only when a missing fact materially changes the solution and cannot be resolved from
  available context/tools.

---

# 23. Final routing principle

For every substantive prompt:

```text
PROMPT
  -> INTENT
  -> CONSTRAINTS
  -> DOMAIN
  -> MODE
  -> EXPERT CANDIDATES
  -> EXPERT SCORING
  -> MINIMUM EFFECTIVE TEAM
  -> T001-T130 COARSE FILTER
  -> TECHNIQUE SCORING
  -> SET OPTIMIZATION
  -> TOOL ROUTING
  -> WORK GRAPH
  -> EXECUTION
  -> CROSS-REVIEW
  -> ADVERSARIAL CRITIC
  -> VERIFICATION
  -> SYNTHESIS
  -> ANSWER
```

The route is a function of the task:

```text
TEAM, TECHNIQUES, TOOLS, REVIEW =
f(intent, domain, complexity, risk, constraints, evidence, implementation_state, cost)
```

Never freeze that function into one permanent team.
