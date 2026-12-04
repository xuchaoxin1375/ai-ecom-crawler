import { useEffect, useState } from "react";
import { useLocation, useSearchParams } from "react-router-dom";
import { Sparkles, Undo2 } from "lucide-react";
import { Button } from "../../components/ui/Button";
import {
  AgentActivityTimeline,
  type AgentActivityTimelineProps,
} from "./AgentActivityTimeline";
import { AgentConversationNext } from "./AgentConversationNext";

export type AgentTimelineVersion = "classic" | "next";

const STORAGE_KEY = "ecom.agentTimeline.version";

function readVersion(): AgentTimelineVersion {
  try {
    return window.localStorage.getItem(STORAGE_KEY) === "classic" ? "classic" : "next";
  } catch {
    return "next";
  }
}

export function AgentConversation(props: AgentActivityTimelineProps) {
  const [version, setVersion] = useState<AgentTimelineVersion>(readVersion);
  const location = useLocation();
  const [searchParams, setSearchParams] = useSearchParams();
  const focus = searchParams.get("focus") === "1";

  function toggleFocus() {
    const next = new URLSearchParams(searchParams);
    if (focus) next.delete("focus");
    else next.set("focus", "1");
    setSearchParams(next, { replace: true, state: location.state });
  }

  useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_KEY, version);
    } catch {
      // localStorage can be unavailable in private or embedded contexts.
    }
  }, [version]);

  useEffect(() => {
    if (!focus) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.key !== "Escape" || event.defaultPrevented) return;
      // Radix dialogs own Escape while one is open.
      if (document.querySelector('[role="dialog"][data-state="open"]')) return;
      event.preventDefault();
      const next = new URLSearchParams(searchParams);
      next.delete("focus");
      setSearchParams(next, { replace: true, state: location.state });
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [focus, location.state, searchParams, setSearchParams]);

  const switchButton = (
    <Button
      size="sm"
      variant="ghost"
      onClick={() => setVersion((current) => (current === "next" ? "classic" : "next"))}
      aria-label={version === "next" ? "返回经典版 Agent 对话" : "返回新版 Agent 对话"}
      title={version === "next" ? "返回经典版；构建数据不变" : "返回新版；构建数据不变"}
    >
      {version === "next" ? (
        <Undo2 size={13} aria-hidden="true" />
      ) : (
        <Sparkles size={13} aria-hidden="true" />
      )}
      {version === "next" ? "返回经典版" : "返回新版"}
    </Button>
  );

  return version === "next" ? (
    <AgentConversationNext
      {...props}
      versionSwitch={switchButton}
      focus={focus}
      onToggleFocus={toggleFocus}
    />
  ) : (
    <AgentActivityTimeline
      {...props}
      versionSwitch={switchButton}
      focus={focus}
      onToggleFocus={toggleFocus}
    />
  );
}
