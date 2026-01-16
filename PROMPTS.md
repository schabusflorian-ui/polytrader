# PROMPTS.md — Reusable Prompt Templates

> Copy-paste these templates when working with Claude. Fill in the [BRACKETS].

---

## Starting a New Feature

```
I want to add a new feature: [FEATURE DESCRIPTION]

Before implementing, let's align:

1. **User Story:** As a [USER TYPE], I want to [ACTION] so that [BENEFIT]

2. **Requirements:**
   - [REQUIREMENT 1]
   - [REQUIREMENT 2]
   - [REQUIREMENT 3]

3. **Constraints:**
   - Must work with existing [COMPONENT]
   - Cannot break [EXISTING FUNCTIONALITY]
   - Performance requirement: [LATENCY/THROUGHPUT]

4. **Questions I have:**
   - [QUESTION 1]
   - [QUESTION 2]

Please propose an implementation approach before writing any code.
Break it down into steps we can implement one at a time.
```

---

## Implementing After Design Approval

```
Let's implement [FEATURE] following the approach we discussed.

Current state:
- [WHAT EXISTS ALREADY]
- [RELEVANT FILES]

Step we're implementing:
- [SPECIFIC STEP FROM BREAKDOWN]

Expected outcome:
- [WHAT SHOULD WORK WHEN DONE]

Please implement this step. Ask if anything is unclear.
```

---

## Debugging

```
I have a bug. Here's what I know:

**Symptom:** 
[WHAT'S HAPPENING]

**Expected behavior:**
[WHAT SHOULD HAPPEN]

**Reproduction steps:**
1. [STEP 1]
2. [STEP 2]
3. [ERROR OCCURS]

**What I've tried:**
- [ATTEMPT 1 AND RESULT]
- [ATTEMPT 2 AND RESULT]

**My hypothesis:**
[WHAT I THINK IS WRONG AND WHY]

**Relevant code:**
[FILE PATH OR CODE SNIPPET]

Help me validate my hypothesis and find the fix.
```

---

## Code Review Request

```
Please review this code critically:

**File:** [FILE PATH]
**Purpose:** [WHAT THIS CODE DOES]

Review for:
1. Correctness — Does it do what it's supposed to?
2. Edge cases — What inputs could break it?
3. Performance — Any obvious bottlenecks?
4. Maintainability — Will this be clear in 6 months?
5. Testing — What tests should exist?

Be harsh. Tell me what a senior engineer would change.
```

---

## Refactoring

```
I want to refactor [COMPONENT/FILE].

**Current problems:**
- [PROBLEM 1: e.g., "too many responsibilities"]
- [PROBLEM 2: e.g., "hard to test"]
- [PROBLEM 3: e.g., "duplicated logic"]

**Goal:**
[WHAT GOOD LOOKS LIKE AFTER REFACTORING]

**Constraints:**
- Must not change external behavior
- Must keep existing tests passing
- [ANY OTHER CONSTRAINTS]

Propose a refactoring plan. We'll execute step by step, 
with tests passing after each step.
```

---

## Adding Tests

```
I need tests for [COMPONENT/FUNCTION].

**What it does:**
[BRIEF DESCRIPTION]

**Key behaviors to test:**
1. [HAPPY PATH]
2. [EDGE CASE 1]
3. [EDGE CASE 2]
4. [ERROR CASE]

**Existing test patterns:**
[LINK TO OR DESCRIPTION OF HOW OTHER TESTS ARE STRUCTURED]

Write tests following our conventions in CONVENTIONS.md.
Use the Arrange-Act-Assert pattern.
```

---

## Performance Investigation

```
I'm seeing performance issues with [COMPONENT].

**Symptom:**
[e.g., "Backtest takes 10 minutes for 1 year of data"]

**Expected:**
[e.g., "Should complete in under 1 minute"]

**What I've measured:**
[ANY PROFILING DATA OR TIMING OBSERVATIONS]

**Suspected bottleneck:**
[MY HYPOTHESIS]

Help me identify the bottleneck and optimize.
Propose solutions from least to most invasive.
```

---

## Architecture Decision

```
I need to make an architecture decision about [TOPIC].

**Context:**
[WHY THIS DECISION IS NEEDED NOW]

**Requirements:**
- [REQUIREMENT 1]
- [REQUIREMENT 2]

**Options I'm considering:**
1. [OPTION 1] — [BRIEF DESCRIPTION]
2. [OPTION 2] — [BRIEF DESCRIPTION]
3. [OPTION 3] — [BRIEF DESCRIPTION]

**My constraints:**
- [CONSTRAINT 1: e.g., "Must work with existing database"]
- [CONSTRAINT 2: e.g., "Team has no experience with X"]

Help me think through the tradeoffs.
What am I not considering?
```

---

## Explaining Code to Me

```
I need to understand [FILE/COMPONENT] better.

Please explain:
1. What is the entry point?
2. How does data flow through this code?
3. What external dependencies does it have?
4. What state does it maintain?
5. What would I need to change to [SPECIFIC MODIFICATION]?
6. What are the failure modes?

Use simple language. I want to truly understand this, not just use it.
```

---

## Starting a Work Session

```
Starting a new work session on polytrader.

Last session we:
- [WHAT WAS ACCOMPLISHED]
- [WHERE WE LEFT OFF]

Today I want to focus on:
- [GOAL 1]
- [GOAL 2]

Please:
1. Check git status and current branch
2. Remind me of any pending items from last session
3. Confirm you've read CLAUDE.md and understand the working style

Let's start with [FIRST TASK].
```

---

## Ending a Work Session

```
Let's wrap up this session.

Please:
1. Summarize what we accomplished
2. List any pending items or blockers
3. Commit all changes with appropriate messages
4. Note anything I should remember for next session

Update SESSION_LOG.md with this session's summary.
```

---

## Quick Task Templates

### Add Error Handling
```
Add error handling to [FUNCTION/FILE].

Consider:
- What external calls can fail?
- What inputs could be invalid?
- What should happen when things fail?

Follow the exception hierarchy in CONVENTIONS.md.
Add appropriate logging for each error case.
```

### Add Logging
```
Add logging to [COMPONENT].

Log:
- Entry/exit of key functions with timing
- External API calls with request/response summary
- State changes
- Errors with full context

Use structlog following our conventions.
```

### Add Validation
```
Add input validation to [FUNCTION/ENDPOINT].

Validate:
- Required fields are present
- Types are correct
- Values are in acceptable ranges
- Business rules are satisfied

Use Pydantic models where appropriate.
Return clear error messages.
```

---

## Trading-Specific Templates

### Implement New Signal
```
I want to implement a new trading signal: [SIGNAL NAME]

**Description:**
[WHAT THE SIGNAL MEASURES]

**Inputs:**
- [INPUT 1: e.g., "OHLCV price data"]
- [INPUT 2: e.g., "Lookback period (default 20)"]

**Output:**
[SIGNAL FORMAT: e.g., "Float between -1 and 1"]

**Reference:**
[PAPER, BOOK, OR DESCRIPTION OF METHODOLOGY]

**Considerations:**
- Must avoid look-ahead bias
- Must handle missing data
- Must be reproducible

Start with the core calculation, then we'll add tests and integration.
```

### Implement Risk Rule
```
I want to implement a new risk rule: [RULE NAME]

**Purpose:**
[WHAT RISK THIS MITIGATES]

**Logic:**
[WHEN THIS RULE TRIGGERS AND WHAT IT DOES]

**Parameters:**
- [PARAM 1 AND DEFAULT]
- [PARAM 2 AND DEFAULT]

**Integration point:**
[WHERE IN THE FLOW THIS GETS CHECKED]

The rule should be testable in isolation.
```

### Backtest a Strategy
```
I want to backtest [STRATEGY NAME].

**Strategy logic:**
[ENTRY/EXIT RULES]

**Data requirements:**
- [SYMBOLS]
- [DATE RANGE]
- [TIMEFRAME]

**Parameters to test:**
- [PARAM 1: RANGE]
- [PARAM 2: RANGE]

**Metrics I care about:**
- [SHARPE, DRAWDOWN, WIN RATE, ETC.]

Let's start by setting up the backtest harness, then implement the strategy.
```

---

*Add new templates as you discover patterns in your workflow.*
