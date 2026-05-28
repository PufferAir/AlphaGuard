# Phase N: [Feature Name] — Design Doc Template

**Date:** [DATE]
**Status:** [DRAFT / REVIEW / APPROVED]
**Phase Duration:** [DURATION] (usually 2-4 days)

---

## Overview

[1-2 paragraph summary of what this phase delivers and why]

**Objective:** [Clear, testable goal. What can developers do after this phase?]

---

## Context & Dependencies

- **Depends on:** [Previous phases]
- **Enables:** [Next phases]
- **Blocks:** [What can't start until this is done]

---

## API Contract

### Pydantic Models

[Specify all new Pydantic models with fields, types, validators]

```python
class Example(BaseModel):
    field1: str
    field2: int
    # ...
```

### Functions & Methods

[Specify all new public functions/methods with signatures and behavior]

```python
async def example_function(arg1: str, arg2: int) -> ExampleResult:
    """Brief description.
    
    Args:
        arg1: Description
        arg2: Description
    
    Returns:
        ExampleResult with fields: ...
    
    Raises:
        SomeException: If ...
        AnotherException: If ...
    """
```

### Error Cases

[What can go wrong? What exceptions are raised? When?]

- **Case 1:** [Error condition] → Raise `ExceptionType` with message "[example]"
- **Case 2:** [Error condition] → Raise `ExceptionType` with message "[example]"

---

## CL Breakdown (3-5 CLs)

### CL 1: [Title]

**Files:**
- `path/to/file1.py`
- `path/to/file2.py`

**What:** [One responsibility. What does this CL accomplish?]

**Tests:** [Which test files validate this CL?]

**Review Gate:**
- ✅ [Specific check]
- ✅ [Specific check]

---

### CL 2: [Title]

**Files:** [...]

**What:** [...]

**Tests:** [...]

**Depends on:** CL 1 (reason why)

**Review Gate:**
- ✅ [Specific check]
- ✅ [Specific check]

---

[Repeat for CL 3, 4, 5 as needed]

---

## Data Model Diagram

[ASCII diagram or table showing relationships between models]

```
APIKey
  ├── owner_id (User)
  ├── quota (QuotaConfig)
  └── rate_limit (RateLimitConfig)

QuotaConfig
  ├── daily_tokens
  ├── monthly_tokens
  └── reset_at
```

---

## Integration Points

### With [Previous Phase]

[How does this phase integrate with the previous one? What calls what?]

### With [Next Phase]

[What does the next phase depend on from this phase?]

### With [Other Layer]

[If cross-layer, explain the contract]

---

## Database Schema (if applicable)

[Describe new tables, fields, indexes, constraints]

```sql
CREATE TABLE api_keys (
    key_id VARCHAR(255) PRIMARY KEY,
    secret_hash VARCHAR(255) NOT NULL,
    owner_id VARCHAR(255) NOT NULL,
    status VARCHAR(50) NOT NULL,
    created_at TIMESTAMP NOT NULL,
    FOREIGN KEY (owner_id) REFERENCES users(id)
);
```

---

## Acceptance Criteria

- [ ] All CLs merged and tests passing
- [ ] >80% coverage on new code
- [ ] `ruff check` + `mypy --strict` clean
- [ ] API docs accurate (if REST endpoints)
- [ ] CL_LOG.md updated with all CLs
- [ ] [Phase-specific criterion]

---

## Next Phase

→ **Phase [N+1]: [Name]**

[Brief note on what's next and how it builds on this phase]

See `design/phase-[N+1]-*.md` (to be created before Phase [N+1] implementation).

---

**Phase [N] Design Approved:** [DATE]
**Ready for Implementation (CL 1-[N])**
