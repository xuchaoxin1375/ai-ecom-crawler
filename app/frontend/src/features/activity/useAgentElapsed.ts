import { useEffect, useState } from "react";
import type { BuildStatus } from "../../lib/api";

const FINISHED_STATES = new Set(["FINISHED", "CANCELLED"]);

function parseTimestamp(value: string | null | undefined): number | null {
  if (!value) return null;
  const parsed = Date.parse(value);
  return Number.isFinite(parsed) ? parsed : null;
}

export function agentElapsedSeconds(
  build: BuildStatus | null,
  now: number,
): number | null {
  if (!build || build.state === "QUEUED") return null;
  const started = parseTimestamp(build.started_at);
  if (FINISHED_STATES.has(build.state)) {
    if (build.elapsed_seconds !== null && build.elapsed_seconds !== undefined) {
      return Math.max(0, Math.round(build.elapsed_seconds));
    }
    const finished = parseTimestamp(build.finished_at);
    if (started !== null && finished !== null) {
      return Math.max(0, Math.round((finished - started) / 1000));
    }
    return build.elapsed_seconds ?? null;
  }
  if (started !== null) {
    return Math.max(0, Math.floor((now - started) / 1000));
  }
  return build.elapsed_seconds ?? null;
}

export function useAgentElapsed(build: BuildStatus | null): number | null {
  const active = Boolean(
    build && !FINISHED_STATES.has(build.state) && build.state !== "QUEUED",
  );
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [active, build?.build_id]);

  return agentElapsedSeconds(build, now);
}
