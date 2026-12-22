# ADR-012: Map-first UI with a bundled offline basemap

Source: Final plan v1.0 §14 (ADR 012), §13.2, §7.3.

- **Status:** Accepted (agreed in Final plan v1.0, 11 Dec 2026)
- **Date:** 2026-12-11
- **Owner role:** D

## Context

The map is the home screen; each store is a node coloured by its state for the selected business date. Click opens the store drill-down (store → till → files → lines → lineage); a button switches to the head-office dashboard. Stack: React + TypeScript + Vite, react-leaflet, Recharts, TanStack Query. Colours are paired with icons and text for accessibility.

## Decision

Map-first UI with a bundled offline basemap.

Status at a glance is the operational need. Bundling the basemap removes the tile-server dependency during live presentations.

## Alternatives considered (rejected)

Not specified in plan v1.0 beyond the tile-server dependency noted above. (OpenStreetMap tiles are used when online.)

## Consequences

- Bundled India GeoJSON outline; the application works offline.
- UI time-boxed to 20% of effort (§22.1); the UI only displays what the API returns and calculates no figures.

## Related

FR14; T19–T21.

## Links

Plan §7.2, §7.3, §13.2, §22.1.
