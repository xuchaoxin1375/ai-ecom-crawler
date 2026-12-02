import { useEffect, useState } from "react";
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
    return window.localStorage.getItem(STORAGE_KEY) === "next" ? "next" : "classic";
  } catch {
    return "classic";
  }
}

export function AgentConversation(props: AgentActivityTimelineProps) {
  const [version, setVersion] = useState<AgentTimelineVersion>(readVersion);

  useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_KEY, version);
    } catch {
      // localStorage can be unavailable in private or embedded contexts.
    }
  }, [version]);

  const switchButton = (
    <Button
      size="sm"
      variant="ghost"
      onClick={() => setVersion((current) => (current === "next" ? "classic" : "next"))}
      aria-label={version === "next" ? "返回经典版 Agent 对话" : "试用新版 Agent 对话"}
      title={
        version === "next"
          ? "返回经典版；构建数据不变"
          : "试用按轮次分组、固定输入框的新版；构建数据不变"
      }
    >
      {version === "next" ? (
        <Undo2 size={13} aria-hidden="true" />
      ) : (
        <Sparkles size={13} aria-hidden="true" />
      )}
      {version === "next" ? "返回经典版" : "试用新版"}
    </Button>
  );

  return version === "next" ? (
    <AgentConversationNext {...props} versionSwitch={switchButton} />
  ) : (
    <AgentActivityTimeline {...props} versionSwitch={switchButton} />
  );
}
