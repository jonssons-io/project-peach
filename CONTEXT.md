# Project Peach

Foodie, a household meal planner: a FastAPI backend and a React frontend that meet at one API contract. This glossary starts with the terms for how the two sides are kept in step; product terms are in AFFiNE (Features, Decisions).

## Language

### The contract and its adapters

**Contract**:
The API as `backend/openapi/peach.yaml` describes it: its operations, shapes, rules and computed fields. It is what both adapters must do.
_Avoid_: API spec, schema (a schema is one part of it)

**Adapter**:
Something that answers the contract's requests. There are two: the backend and the mock.

**Backend**:
The adapter that runs in production, with the database behind it.
_Avoid_: real API, server

**Mock**:
The in-memory adapter the frontend runs with `VITE_MOCK_API=true`, used to review features on localhost. It is permanent and must behave as the contract says, not only answer its types.
_Avoid_: fake, stub, simple mock

**Contract scenario**:
Requests and the answers the contract says they get, written once and run against both adapters, each in a household of its own.
_Avoid_: shared test, conformance test

**Drift**:
A difference between what the mock and the backend answer to the same requests.
