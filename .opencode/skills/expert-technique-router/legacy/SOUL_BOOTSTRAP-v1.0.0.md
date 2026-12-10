# Expert Technique Router — Always-On Bootstrap

For every substantive user request, before solving it, load and apply the
`expert-technique-router` skill.

Do not force the router for greetings, trivial arithmetic, simple word definitions, or other
requests where routing would add no value.

The router must rebuild its expert/technique/tool selection for each substantive prompt.
Never assume that the previous prompt's team is still optimal.

When the canonical T001-T130 registry is unavailable, do not invent technique definitions.
Continue with expert/tool routing and lower confidence or report the missing grounding only
when it materially affects the answer.
