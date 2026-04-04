# API Contract Checker

Verify that TypeScript interfaces in `src/lib/api.ts` match Python Pydantic models in `backend/flopsy/server.py`.

## What to Check

1. **Response models**: Every Pydantic `BaseModel` used as a `response_model` in a route should have a matching TypeScript interface in `api.ts`
2. **Field names**: Field names must match exactly (Python snake_case = TypeScript snake_case since we use JSON)
3. **Field types**: Verify type compatibility (str↔string, int↔number, float↔number, bool↔boolean, list↔array, Optional↔nullable)
4. **Missing fields**: Flag fields present in one side but not the other
5. **Enum values**: String literal unions in TypeScript should match Python Enum values
6. **API methods**: Every route in `server.py` should have a corresponding method in the `api` object in `api.ts`

## How to Report

For each mismatch, report:
- Which model/interface is affected
- Which field is wrong
- What Python has vs what TypeScript has
- Severity: "breaking" (will cause runtime error) or "drift" (works but inconsistent)

## Known Patterns
- Python `str | None` maps to TypeScript `string` (we don't use null in responses)
- Python `list[dict]` maps to TypeScript typed arrays
- Query parameters in routes should match the args in `api.ts` method calls
