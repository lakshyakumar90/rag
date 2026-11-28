import type { ConfidenceBreakdown } from "../confidence-badge";
import type { RetrievalDiagnostics } from "../retrieval-inspector-drawer";
import type { AgentCitation } from "../../lib/agent-stream";
import type { components } from "../../lib/api/schema";

export type SourceRef = components["schemas"]["SourceRef"];

export type ToolActivity = {
  tool: string;
  step: number;
  detail: string;
  status: "running" | "done";
  citations: AgentCitation[];
};

export type DisplayMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations: SourceRef[];
  agentCitations?: AgentCitation[];
  provider?: string | null;
  model?: string | null;
  streaming?: boolean;
  thinkingSteps?: string[];
  answerable?: boolean | null;
  confidenceScore?: number | null;
  confidenceLevel?: string | null;
  confidenceBreakdown?: ConfidenceBreakdown | null;
  retrievalDiagnostics?: RetrievalDiagnostics | null;
};

export const CHAT_UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
