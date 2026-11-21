# Leader review 002 — first implementation inspection

Scope: source inspection only, not executed behavior. Upstream HEAD verified as `ddd4db36208d9c8e49f3b2436efda97baecb5433`.

1. `Store.get` returns a detached dict; `save` protects only the write. A worker and cancel/revision handler can both read the same task and overwrite each other's changes. Before accepting cancellation/revision behavior, introduce an atomic mutation or optimistic version check, or demonstrate a single writer contract covering all entry points. Test the interleaving, not merely sequential saves.
2. `Bilibili.normalize` currently omits published_at and retrieved_at. Preserve source publication values and acquisition time with explicit unknowns; market time-window filters cannot rely on task creation time. Verify actual CLI fields before mapping.
3. `BACKEND_VERSION` is a constant but executable is resolved from PATH. Validate the runtime version (without installing/upgrading automatically) or report detected version separately. A claimed pinned provenance must describe what actually ran.
4. ResearchBrief currently lists five sources. This is a scaffold, not scope completion: academic, local and original GPTR paths remain required. Do not allow the first Bilibili vertical slice to replace the agreed full resource pool.

These are review findings awaiting coding response and behavioral tests, not asserted reproduced production failures.
