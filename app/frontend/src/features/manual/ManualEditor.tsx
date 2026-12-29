import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Check, FileCode2, Save, X } from "lucide-react";
import {
  checkManualSelector,
  createManualDraft,
  createManualSample,
  createManualTrial,
  getManualDraft,
  getManualSample,
  updateManualDraft,
  type ManualDocument,
  type ManualDraft,
  type ManualSample,
  type ManualSamplePreview,
  type ManualSelectorValue,
  type ManualSource,
  type ManualTrial,
  type ManualTrialIssue,
} from "../../lib/api";
import { ApiError } from "../../lib/apiCore";
import { formatTime } from "../../lib/format";
import { useMediaQuery } from "../../lib/useMediaQuery";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { ConfirmActionDialog } from "../../components/ui/ConfirmActionDialog";
import { InlineNotice } from "../../components/ui/InlineNotice";
import { Tabs } from "../../components/ui/Tabs";
import { Toast, useToast } from "../../components/ui/Toast";
import { SplitPane } from "../../components/ui/SplitPane";
import { ManualBlueprint } from "./ManualBlueprint";
import { ManualConflictDialog } from "./ManualConflictDialog";
import { ManualFieldPanel } from "./ManualFieldPanel";
import { ManualPickMenu, type PickChoice } from "./ManualPickMenu";
import type { PickerFieldPayload, PickerMessage } from "./manualPicker";
import { ManualPreview } from "./ManualPreview";
import { ManualPublishDialog } from "./ManualPublishDialog";
import { ManualResultsPanel, type ResultsTab } from "./ManualResultsPanel";
import { ManualSampleBar } from "./ManualSampleBar";
import {
  ATTR_SOURCE_TYPES,
  cloneDocument,
  fieldEntries,
  makeSourceFromChoice,
  newField,
  normalizeManualDocument,
  selectorText,
  sourceSelector,
  validateManualDocument,
  type ManualValidationIssue,
} from "./manualDocument";
import {
  issuePathFieldKey,
  issueSourcePath,
  parseApiIssues,
  trialIsStale,
  type PickMode,
  type SelectorCheckState,
} from "./manualUi";

interface ManualEditorProps {
  nodeId: string;
  taskName: string;
  taskEntryUrl: string;
  initialDraft: ManualDraft;
  readOnly: boolean;
}

type NarrowPane = "blueprint" | "field" | "preview";

interface PendingSourcePick {
  fieldKey: string;
  source: ManualSource;
  addTrim: boolean;
  choiceLabel: string;
}

interface RowPickState {
  selector: string;
  signature: string;
  busy: boolean;
  check: SelectorCheckState | null;
}

interface ConfirmRequest {
  title: string;
  description: string;
  consequence: string;
  confirmLabel: string;
  tone?: "warning" | "danger";
  onConfirm: () => void;
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

function sourceCheckSignature(
  sampleId: string | null,
  rowSelector: ManualSelectorValue | undefined,
  source: ManualSource,
): string {
  return JSON.stringify([sampleId, rowSelector ?? null, source]);
}

export function ManualEditor({
  nodeId,
  taskName,
  taskEntryUrl,
  initialDraft,
  readOnly,
}: ManualEditorProps) {
  const draftId = initialDraft.draft_id;
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { toast, showToast, dismissToast } = useToast();
  const isWide = useMediaQuery("(min-width: 1280px)");

  const initialDocument = useMemo(
    () => normalizeManualDocument(initialDraft.document),
    [initialDraft.document],
  );
  const [ruleDocument, setRuleDocument] = useState<ManualDocument>(initialDocument);
  const [savedSerialized, setSavedSerialized] = useState(() =>
    JSON.stringify(initialDocument),
  );
  const [revision, setRevision] = useState(initialDraft.revision);
  const [updatedAt, setUpdatedAt] = useState(initialDraft.updated_at);
  const dirty = JSON.stringify(ruleDocument) !== savedSerialized;

  const [activeSampleId, setActiveSampleId] = useState<string | null>(
    initialDraft.samples?.[0]?.sample_id ?? null,
  );
  const [sampleUrl, setSampleUrl] = useState(
    initialDraft.samples?.[0]?.requested_url || taskEntryUrl || "",
  );
  const [preview, setPreview] = useState<ManualSamplePreview | null>(null);
  const [previewLoading, setPreviewLoading] = useState(
    Boolean(initialDraft.samples?.[0]?.sample_id),
  );
  const [previewError, setPreviewError] = useState("");
  const [previewNonce, setPreviewNonce] = useState(0);
  const [sampleBusy, setSampleBusy] = useState(false);
  const [sampleError, setSampleError] = useState<{
    message: string;
    code?: string;
  } | null>(null);

  const [selectedFieldKey, setSelectedFieldKey] = useState<string | null>(
    () => Object.keys(initialDocument.fields)[0] ?? null,
  );
  const [rowCheckState, setRowCheckState] = useState<SelectorCheckState | null>(null);
  const [sourceChecks, setSourceChecks] = useState<Record<string, SelectorCheckState>>(
    {},
  );
  const [highlightTarget, setHighlightTarget] = useState<{
    fieldKey: string;
    sourceIndex: number;
  } | null>(null);
  const [trial, setTrial] = useState<ManualTrial | null>(
    initialDraft.latest_trial ?? null,
  );
  const [trialBusy, setTrialBusy] = useState<"page" | "advance" | null>(null);
  const [trialError, setTrialError] = useState("");
  const [resultsTab, setResultsTab] = useState<ResultsTab>("results");

  const [pickMode, setPickModeState] = useState<PickMode>("idle");
  const [rowPick, setRowPick] = useState<RowPickState | null>(null);
  const [fieldPick, setFieldPick] = useState<PickerFieldPayload | null>(null);
  const [pendingSourcePick, setPendingSourcePick] = useState<PendingSourcePick | null>(
    null,
  );

  const [saveBusy, setSaveBusy] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [saveIssues, setSaveIssues] = useState<ManualValidationIssue[]>([]);
  const [conflict, setConflict] = useState<{
    currentRevision: number;
    error: string;
    busy: boolean;
  } | null>(null);
  const [publishOpen, setPublishOpen] = useState(false);
  const [confirmAction, setConfirmAction] = useState<ConfirmRequest | null>(null);
  const [leaveHref, setLeaveHref] = useState<string | null>(null);
  const [narrowPane, setNarrowPane] = useState<NarrowPane>("preview");
  const saveHandlerRef = useRef<() => void>(() => undefined);

  useEffect(() => {
    if (!activeSampleId) {
      setPreviewLoading(false);
      return;
    }
    if (preview && preview.sample.sample_id === activeSampleId) {
      setPreviewLoading(false);
      return;
    }
    let cancelled = false;
    setPreviewLoading(true);
    setPreviewError("");
    getManualSample(draftId, activeSampleId)
      .then((data) => {
        if (cancelled) return;
        setPreview(data);
      })
      .catch((error: unknown) => {
        if (!cancelled) setPreviewError(errorText(error));
      })
      .finally(() => {
        if (!cancelled) setPreviewLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [activeSampleId, draftId, preview, previewNonce]);

  useEffect(() => {
    if (!dirty || readOnly) return;
    function onBeforeUnload(event: BeforeUnloadEvent) {
      event.preventDefault();
      event.returnValue = "";
    }
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, [dirty, readOnly]);

  useEffect(() => {
    if (!dirty) return;
    function onClick(event: MouseEvent) {
      if (
        event.defaultPrevented ||
        event.button !== 0 ||
        event.metaKey ||
        event.ctrlKey ||
        event.shiftKey ||
        event.altKey
      ) {
        return;
      }
      const target = event.target as Element | null;
      const anchor = target?.closest?.("a[href]") as HTMLAnchorElement | null;
      if (!anchor) return;
      if (anchor.target && anchor.target !== "_self") return;
      if (anchor.hasAttribute("download")) return;
      const href = anchor.getAttribute("href") || "";
      if (!href || href.startsWith("#") || href.startsWith("javascript:")) return;
      let url: URL;
      try {
        url = new URL(anchor.href, window.location.href);
      } catch {
        return;
      }
      if (url.origin !== window.location.origin) return;
      if (
        url.pathname === window.location.pathname &&
        url.search === window.location.search
      ) {
        return;
      }
      event.preventDefault();
      event.stopPropagation();
      setLeaveHref(`${url.pathname}${url.search}${url.hash}`);
    }
    document.addEventListener("click", onClick, true);
    return () => document.removeEventListener("click", onClick, true);
  }, [dirty]);

  const localIssues = useMemo(
    () => validateManualDocument(ruleDocument),
    [ruleDocument],
  );
  const allIssues = useMemo(() => {
    const map = new Map<string, ManualValidationIssue>();
    for (const issue of [...localIssues, ...saveIssues]) {
      map.set(`${issue.path}|${issue.code}|${issue.message}`, issue);
    }
    return [...map.values()];
  }, [localIssues, saveIssues]);

  const rowSignature = useMemo(
    () => JSON.stringify([activeSampleId, ruleDocument.record.selector ?? null]),
    [activeSampleId, ruleDocument.record.selector],
  );
  const activeRowCheck =
    rowCheckState && rowCheckState.signature === rowSignature ? rowCheckState : null;

  const activeSourceChecks = useMemo(() => {
    const next: Record<string, SelectorCheckState> = {};
    for (const [key, state] of Object.entries(sourceChecks)) {
      const [fieldKey, indexRaw] = key.split("#");
      const source = ruleDocument.fields[fieldKey ?? ""]?.sources?.[Number(indexRaw)];
      if (!source) continue;
      if (
        state.signature ===
        sourceCheckSignature(activeSampleId, ruleDocument.record.selector, source)
      ) {
        next[key] = state;
      }
    }
    return next;
  }, [sourceChecks, ruleDocument.fields, ruleDocument.record.selector, activeSampleId]);

  const trialStale = useMemo(
    () =>
      trialIsStale(trial, {
        revision,
        sampleId: activeSampleId,
        sampleStale: Boolean(preview?.sample.stale),
        dirty,
      }),
    [trial, revision, activeSampleId, preview?.sample.stale, dirty],
  );

  const highlightFieldSelector = useMemo<ManualSelectorValue | undefined>(() => {
    if (!highlightTarget) return undefined;
    const source =
      ruleDocument.fields[highlightTarget.fieldKey]?.sources?.[
        highlightTarget.sourceIndex
      ];
    return source ? sourceSelector(source) : undefined;
  }, [ruleDocument.fields, highlightTarget]);

  function changeDocument(mutator: (draft: ManualDocument) => void) {
    setRuleDocument((previous) => {
      const next = cloneDocument(previous);
      mutator(next);
      return next;
    });
    setSaveError("");
    setSaveIssues([]);
  }

  const runSourceCheckWith = useCallback(
    async (
      fieldKey: string,
      sourceIndex: number,
      sourceOverride?: ManualSource,
      rowSelectorOverride?: ManualSelectorValue,
    ) => {
      const source =
        sourceOverride ?? ruleDocument.fields[fieldKey]?.sources?.[sourceIndex];
      if (!source || source.type === "constant") return;
      const key = `${fieldKey}#${sourceIndex}`;
      const rowSelector = rowSelectorOverride ?? ruleDocument.record.selector;
      const signature = sourceCheckSignature(activeSampleId, rowSelector, source);
      if (!activeSampleId) {
        setSourceChecks((prev) => ({
          ...prev,
          [key]: { signature, error: "请先抓取样本后再校验。" },
        }));
        return;
      }
      if (!rowSelector || !selectorText(rowSelector).trim()) {
        setSourceChecks((prev) => ({
          ...prev,
          [key]: { signature, error: "请先设置并校验行选择器。" },
        }));
        return;
      }
      const selector = sourceSelector(source);
      if (!selector || !sourceTextValue(selector).trim()) {
        setSourceChecks((prev) => ({
          ...prev,
          [key]: { signature, error: "选择器不能为空。" },
        }));
        return;
      }
      setSourceChecks((prev) => ({
        ...prev,
        [key]: { signature, busy: true },
      }));
      try {
        const result = await checkManualSelector(draftId, {
          sample_id: activeSampleId,
          scope: "field",
          selector,
          row_selector: rowSelector,
          ...(ATTR_SOURCE_TYPES.has(source.type) && source.attr
            ? { attr: source.attr }
            : {}),
        });
        setSourceChecks((prev) => ({
          ...prev,
          [key]: { signature, result },
        }));
      } catch (error) {
        const apiError = error instanceof ApiError ? error : null;
        let message = errorText(error);
        if (apiError?.code === "VALIDATION_ERROR") {
          const issues = parseApiIssues(apiError.details);
          if (issues.length) message = issues.map((item) => item.message).join("；");
        }
        setSourceChecks((prev) => ({
          ...prev,
          [key]: { signature, error: message },
        }));
      }
    },
    [activeSampleId, ruleDocument.fields, ruleDocument.record.selector, draftId],
  );

  const runRowCheckCandidate = useCallback(
    async (selector: string, signature: string) => {
      if (!activeSampleId) {
        setRowPick((current) =>
          current && current.signature === signature
            ? {
                ...current,
                busy: false,
                check: { signature, error: "请先抓取样本后再校验。" },
              }
            : current,
        );
        return;
      }
      try {
        const result = await checkManualSelector(draftId, {
          sample_id: activeSampleId,
          scope: "row",
          selector,
        });
        setRowPick((current) =>
          current && current.signature === signature
            ? { ...current, busy: false, check: { signature, result } }
            : current,
        );
      } catch (error) {
        const apiError = error instanceof ApiError ? error : null;
        let message = errorText(error);
        if (apiError?.code === "VALIDATION_ERROR") {
          const issues = parseApiIssues(apiError.details);
          if (issues.length) message = issues.map((item) => item.message).join("；");
        }
        setRowPick((current) =>
          current && current.signature === signature
            ? { ...current, busy: false, check: { signature, error: message } }
            : current,
        );
      }
    },
    [activeSampleId, draftId],
  );

  async function handleCheckRow() {
    const selector = ruleDocument.record.selector;
    if (!selector || !selectorText(selector).trim()) return;
    if (!activeSampleId) {
      setRowCheckState({
        signature: rowSignature,
        error: "请先抓取样本后再校验。",
      });
      return;
    }
    setRowCheckState({ signature: rowSignature, busy: true });
    try {
      const result = await checkManualSelector(draftId, {
        sample_id: activeSampleId,
        scope: "row",
        selector,
      });
      setRowCheckState({ signature: rowSignature, result });
    } catch (error) {
      const apiError = error instanceof ApiError ? error : null;
      let message = errorText(error);
      if (apiError?.code === "VALIDATION_ERROR") {
        const issues = parseApiIssues(apiError.details);
        if (issues.length) message = issues.map((item) => item.message).join("；");
      }
      setRowCheckState({ signature: rowSignature, error: message });
    }
  }

  async function handleFetchSample() {
    if (readOnly || sampleBusy) return;
    setSampleBusy(true);
    setSampleError(null);
    try {
      const result = await createManualSample(draftId, {
        url: sampleUrl.trim() || undefined,
        engine: ruleDocument.fetch.engine,
      });
      setPreview(result);
      setActiveSampleId(result.sample.sample_id);
      setPreviewError("");
      setRowCheckState(null);
      setSourceChecks({});
      setRowPick(null);
      setFieldPick(null);
      setPendingSourcePick(null);
      setHighlightTarget(null);
      setPickModeState("idle");
      showToast(
        "success",
        `样本已抓取：HTTP ${result.sample.status}，引擎 ${
          result.sample.engine === "browser" ? "浏览器渲染" : "静态 HTML"
        }。`,
      );
    } catch (error) {
      const apiError = error instanceof ApiError ? error : null;
      setPreview((previous) =>
        previous
          ? { ...previous, sample: { ...previous.sample, stale: true } }
          : previous,
      );
      const previousSample = apiError?.details?.previous_sample as
        ManualSample | undefined;
      if (!preview && previousSample?.sample_id) {
        setActiveSampleId(previousSample.sample_id);
      }
      setSampleError({ message: errorText(error), code: apiError?.code });
    } finally {
      setSampleBusy(false);
    }
  }

  function handleEngineChange(engine: "static" | "browser") {
    changeDocument((draft) => {
      draft.fetch = { engine };
    });
    if (preview && preview.sample.engine !== engine) {
      setPreview((previous) =>
        previous
          ? { ...previous, sample: { ...previous.sample, stale: true } }
          : previous,
      );
    }
  }

  async function saveDraft(
    options: { silent?: boolean } = {},
  ): Promise<ManualDraft | null> {
    if (readOnly) return null;
    if (localIssues.length > 0) {
      setSaveIssues(localIssues);
      setSaveError("草稿有未通过校验的字段，请先修正标红项后再保存。");
      return null;
    }
    setSaveBusy(true);
    setSaveError("");
    setSaveIssues([]);
    try {
      const updated = await updateManualDraft(draftId, {
        document: ruleDocument,
        revision,
      });
      const normalized = normalizeManualDocument(updated.document);
      setRuleDocument(normalized);
      setSavedSerialized(JSON.stringify(normalized));
      setRevision(updated.revision);
      setUpdatedAt(updated.updated_at);
      if (!options.silent) {
        showToast("success", `草稿已保存为修订 r${updated.revision}。`);
      }
      return { ...updated, document: normalized };
    } catch (error) {
      if (error instanceof ApiError && error.code === "REVISION_CONFLICT") {
        setConflict({
          currentRevision: Number(error.details.revision ?? 0),
          error: "",
          busy: false,
        });
        return null;
      }
      if (error instanceof ApiError && error.code === "VALIDATION_ERROR") {
        const issues = parseApiIssues(error.details).map((issue) => ({
          path: issue.path,
          code: issue.code,
          message: issue.message,
        }));
        setSaveIssues(issues);
        setSaveError(
          issues.length
            ? `校验失败：${issues[0]?.message ?? error.message}${
                issues.length > 1 ? `（共 ${issues.length} 项）` : ""
              }`
            : error.message,
        );
        return null;
      }
      setSaveError(errorText(error));
      return null;
    } finally {
      setSaveBusy(false);
    }
  }

  async function handleSave() {
    if (readOnly || saveBusy || trialBusy) return;
    if (!dirty) {
      showToast("info", "草稿没有未保存的更改。");
      return;
    }
    await saveDraft();
  }

  saveHandlerRef.current = () => {
    if (!readOnly) void handleSave();
  };

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "s") {
        return;
      }
      event.preventDefault();
      saveHandlerRef.current();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  async function runTrial(verifyAdvance: boolean) {
    if (readOnly || trialBusy) return;
    if (!activeSampleId || !preview) {
      setTrialError("请先抓取样本页后再试跑。");
      return;
    }
    if (preview.sample.stale) {
      setTrialError("当前样本已标记为旧样本，请重新抓取样本后再试跑。");
      return;
    }
    if (verifyAdvance && ruleDocument.advance.type === "none") return;
    if (dirty && localIssues.length > 0) {
      setSaveIssues(localIssues);
      setSaveError("草稿有未通过校验的字段，请先修正标红项后再试跑。");
      setTrialError("草稿有未通过校验的字段，先修正后再试跑。");
      return;
    }
    setTrialBusy(verifyAdvance ? "advance" : "page");
    setTrialError("");
    try {
      let workingRevision = revision;
      if (dirty) {
        const saved = await saveDraft({ silent: true });
        if (!saved) return;
        workingRevision = saved.revision;
      }
      const result = await createManualTrial(draftId, {
        revision: workingRevision,
        sample_id: activeSampleId,
        verify_advance: verifyAdvance,
      });
      setTrial(result);
      setResultsTab(result.blockers.length ? "checks" : "results");
      showToast(
        "success",
        verifyAdvance
          ? `翻页验证完成（修订 r${result.revision}）。`
          : `试跑完成（修订 r${result.revision}）。`,
      );
    } catch (error) {
      const apiError = error instanceof ApiError ? error : null;
      if (apiError?.code === "TRIAL_STALE") {
        const details = apiError.details;
        if (details.reason === "sample_stale" || details.sample_stale) {
          setPreview((previous) =>
            previous
              ? { ...previous, sample: { ...previous.sample, stale: true } }
              : previous,
          );
          setTrialError(apiError.message);
        } else if (typeof details.current_revision === "number") {
          setConflict({
            currentRevision: details.current_revision,
            error: "",
            busy: false,
          });
        } else {
          setTrialError(apiError.message);
        }
      } else if (apiError?.code === "VALIDATION_ERROR") {
        const issues = parseApiIssues(apiError.details).map((issue) => ({
          path: issue.path,
          code: issue.code,
          message: issue.message,
        }));
        setSaveIssues(issues);
        setTrialError(
          issues.length
            ? issues.map((issue) => issue.message).join("；")
            : apiError.message,
        );
      } else {
        setTrialError(errorText(error));
      }
    } finally {
      setTrialBusy(null);
    }
  }

  function cancelRowPick() {
    setRowPick(null);
    setPickModeState("idle");
    requestAnimationFrame(() =>
      document.getElementById("manual-row-pick-button")?.focus(),
    );
  }

  function confirmRowPick() {
    if (!rowPick || rowPick.busy) return;
    const result = rowPick.check?.result;
    if (!result || result.row_count < 1) return;
    changeDocument((draft) => {
      draft.record.selector = rowPick.selector;
    });
    setRowCheckState(rowPick.check);
    setRowPick(null);
    setPickModeState("idle");
    requestAnimationFrame(() =>
      document.getElementById("manual-row-selector")?.focus(),
    );
  }

  function cancelFieldPick() {
    setFieldPick(null);
    setPendingSourcePick(null);
    requestAnimationFrame(() =>
      document.getElementById("manual-pick-field-button")?.focus(),
    );
  }

  function handleSetPickMode(mode: PickMode) {
    if (readOnly) return;
    setPickModeState(mode);
    if (mode === "row" || mode === "advance" || mode === "idle") {
      setFieldPick(null);
      setPendingSourcePick(null);
    }
    if (mode === "field" || mode === "advance" || mode === "idle") {
      setRowPick(null);
    }
    if (mode === "idle") {
      setHighlightTarget(null);
    }
  }

  useEffect(() => {
    if (fieldPick) return;
    if (
      !rowPick &&
      pickMode !== "row" &&
      pickMode !== "field" &&
      pickMode !== "advance"
    ) {
      return;
    }
    function onKeyDown(event: KeyboardEvent) {
      if (event.key !== "Escape") return;
      event.preventDefault();
      setRowPick(null);
      setPickModeState("idle");
      setFieldPick(null);
      setPendingSourcePick(null);
      requestAnimationFrame(() => {
        const target =
          pickMode === "advance"
            ? document.getElementById("manual-advance-pick-button")
            : document.getElementById("manual-row-pick-button");
        target?.focus();
      });
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [fieldPick, rowPick, pickMode]);

  function handlePickerMessage(message: PickerMessage) {
    if (readOnly) return;
    if (message.type === "row-picked") {
      setPickModeState("idle");
      setFieldPick(null);
      setPendingSourcePick(null);
      const signature = JSON.stringify([activeSampleId, message.selector]);
      setRowPick({
        selector: message.selector,
        signature,
        busy: true,
        check: null,
      });
      void runRowCheckCandidate(message.selector, signature);
      return;
    }
    if (message.type === "field-picked") {
      setPickModeState("idle");
      setRowPick(null);
      setFieldPick({
        selector: message.selector,
        rowIndex: message.rowIndex,
        tag: message.tag,
        text: message.text,
        html: message.html,
        link: message.link,
        image: message.image,
        attrs: message.attrs,
      });
      setPendingSourcePick(null);
      return;
    }
    if (message.type === "field-outside") {
      showToast("info", "请在已识别的记录行内点击元素；也可先重新选行。");
      return;
    }
    if (message.type === "advance-picked") {
      setPickModeState("idle");
      setRowPick(null);
      setFieldPick(null);
      setPendingSourcePick(null);
      changeDocument((draft) => {
        draft.advance = { type: "next_link", selector: message.selector };
      });
    }
  }

  function createFieldFromPick(choice: PickChoice) {
    if (!fieldPick) return;
    const built = makeSourceFromChoice(fieldPick, choice);
    if (!built) return;
    const { key, field } = newField(ruleDocument, built.fieldType);
    field.sources = [built.source];
    field.transforms = built.addTrim ? [{ op: "trim" }] : [];
    changeDocument((draft) => {
      draft.fields[key] = field;
    });
    setSelectedFieldKey(key);
    setNarrowPane("field");
    setFieldPick(null);
    setPendingSourcePick(null);
    setPickModeState("idle");
    void runSourceCheckWith(key, 0, built.source);
  }

  function applySourceToField(
    fieldKey: string,
    mode: "replace" | "append",
    source: ManualSource,
    addTrim: boolean,
  ) {
    const current = ruleDocument.fields[fieldKey];
    if (!current) return;
    const targetIndex = mode === "replace" ? 0 : current.sources.length;
    changeDocument((draft) => {
      const field = draft.fields[fieldKey];
      if (!field) return;
      if (mode === "replace") {
        if (field.sources.length > 0) field.sources[0] = source;
        else field.sources.push(source);
      } else {
        field.sources.push(source);
      }
      if (addTrim && field.transforms.length === 0) {
        field.transforms.push({ op: "trim" });
      }
    });
    setSourceChecks((prev) => {
      const next: Record<string, SelectorCheckState> = {};
      for (const [key, state] of Object.entries(prev)) {
        if (!key.startsWith(`${fieldKey}#`)) next[key] = state;
      }
      return next;
    });
    setFieldPick(null);
    setPendingSourcePick(null);
    setPickModeState("idle");
    setSelectedFieldKey(fieldKey);
    setNarrowPane("field");
    void runSourceCheckWith(fieldKey, targetIndex, source);
  }

  function handlePickChoice(choice: PickChoice) {
    if (!fieldPick) return;
    const built = makeSourceFromChoice(fieldPick, choice);
    if (!built) return;
    const field =
      selectedFieldKey && ruleDocument.fields[selectedFieldKey]
        ? ruleDocument.fields[selectedFieldKey]
        : null;
    if (!field) {
      createFieldFromPick(choice);
      return;
    }
    if (!selectedFieldKey) return;
    if (field.sources.length === 0) {
      applySourceToField(
        selectedFieldKey,
        "replace",
        built.source,
        built.addTrim && field.transforms.length === 0,
      );
      return;
    }
    setPendingSourcePick({
      fieldKey: selectedFieldKey,
      source: built.source,
      addTrim: built.addTrim && field.transforms.length === 0,
      choiceLabel: choice.label,
    });
  }

  function handleLocateSource(fieldKey: string, sourceIndex: number) {
    setHighlightTarget({ fieldKey, sourceIndex });
    setPickModeState("idle");
  }

  function handleCheckSource(fieldKey: string, sourceIndex: number) {
    void runSourceCheckWith(fieldKey, sourceIndex);
  }

  function handleAddField() {
    if (readOnly) return;
    const { key, field } = newField(ruleDocument, "text");
    changeDocument((draft) => {
      draft.fields[key] = field;
    });
    setSelectedFieldKey(key);
    setNarrowPane("field");
  }

  function handleMoveField(key: string, direction: -1 | 1) {
    changeDocument((draft) => {
      const entries = Object.entries(draft.fields);
      const index = entries.findIndex(([entryKey]) => entryKey === key);
      const target = index + direction;
      if (index < 0 || target < 0 || target >= entries.length) return;
      const [item] = entries.splice(index, 1);
      if (!item) return;
      entries.splice(target, 0, item);
      draft.fields = Object.fromEntries(entries);
    });
  }

  function requestRemoveField(key: string) {
    if (readOnly) return;
    const field = ruleDocument.fields[key];
    if (!field) return;
    setConfirmAction({
      title: `删除字段「${field.label || key}」？`,
      description: "该字段及其来源链、处理链与输出列会从当前草稿中移除。",
      consequence: `字段键 ${key}；保存前仍可通过重新载入或修改恢复，保存后无法从旧修订自动找回。`,
      confirmLabel: "删除字段",
      tone: "danger",
      onConfirm: () => {
        const remaining = Object.keys(ruleDocument.fields).filter(
          (item) => item !== key,
        );
        changeDocument((draft) => {
          delete draft.fields[key];
          if (draft.record.key_fields) {
            const nextKeys = draft.record.key_fields.filter((item) => item !== key);
            if (nextKeys.length > 0) draft.record.key_fields = nextKeys;
            else delete draft.record.key_fields;
          }
        });
        if (selectedFieldKey === key) setSelectedFieldKey(remaining[0] ?? null);
        setSourceChecks((prev) =>
          Object.fromEntries(
            Object.entries(prev).filter(
              ([entryKey]) => !entryKey.startsWith(`${key}#`),
            ),
          ),
        );
        if (highlightTarget?.fieldKey === key) setHighlightTarget(null);
        if (fieldPick || pendingSourcePick?.fieldKey === key) {
          setFieldPick(null);
          setPendingSourcePick(null);
        }
        setConfirmAction(null);
      },
    });
  }

  function requestRemoveSource(fieldKey: string, index: number) {
    if (readOnly) return;
    setConfirmAction({
      title: `删除来源 ${index + 1}？`,
      description: "删除后剩余来源按原顺序前移，回退行为会随之改变。",
      consequence: `字段 ${fieldKey} 的第 ${index + 1} 条来源及其校验结果会被移除。`,
      confirmLabel: "删除来源",
      tone: "warning",
      onConfirm: () => {
        changeDocument((draft) => {
          draft.fields[fieldKey]?.sources.splice(index, 1);
        });
        setSourceChecks((prev) =>
          Object.fromEntries(
            Object.entries(prev).filter(
              ([entryKey]) => !entryKey.startsWith(`${fieldKey}#`),
            ),
          ),
        );
        if (highlightTarget?.fieldKey === fieldKey) setHighlightTarget(null);
        setConfirmAction(null);
      },
    });
  }

  function locateIssue(issue: ManualTrialIssue | ManualValidationIssue) {
    const fieldKey =
      ("field" in issue ? issue.field : null) ?? issuePathFieldKey(issue.path);
    if (fieldKey && ruleDocument.fields[fieldKey]) {
      setSelectedFieldKey(fieldKey);
      setNarrowPane("field");
      const sourceIndex =
        ("source_index" in issue ? issue.source_index : null) ??
        issueSourcePath(issue.path);
      const targetId =
        sourceIndex !== null && sourceIndex !== undefined
          ? `manual-source-${fieldKey}-${sourceIndex}`
          : null;
      const transformMatch = /\.transforms\[(\d+)\]/.exec(issue.path);
      const transformId = transformMatch
        ? `manual-transform-${fieldKey}-${transformMatch[1]}`
        : null;
      if (typeof sourceIndex === "number") {
        setHighlightTarget({ fieldKey, sourceIndex });
      }
      requestAnimationFrame(() => {
        const element =
          (transformId ? document.getElementById(transformId) : null) ??
          (targetId ? document.getElementById(targetId) : null);
        if (element) {
          element.scrollIntoView?.({ block: "center" });
          const focusable = element.querySelector<HTMLElement>(
            "input, select, textarea, button",
          );
          focusable?.focus();
        } else {
          document.getElementById("manual-field-label")?.focus();
        }
      });
      return;
    }
    setNarrowPane("blueprint");
    requestAnimationFrame(() => {
      if (issue.path.startsWith("advance")) {
        const title = document.getElementById("manual-advance-card-title");
        title?.closest("section")?.scrollIntoView?.({ block: "center" });
        document.getElementById("manual-advance-type")?.focus();
      } else {
        const input = document.getElementById("manual-row-selector");
        input?.scrollIntoView?.({ block: "center" });
        input?.focus();
      }
    });
  }

  async function reloadConflict() {
    if (!conflict || conflict.busy) return;
    setConflict({ ...conflict, busy: true, error: "" });
    try {
      const latest = await getManualDraft(draftId);
      const normalized = normalizeManualDocument(latest.document);
      setRuleDocument(normalized);
      setSavedSerialized(JSON.stringify(normalized));
      setRevision(latest.revision);
      setUpdatedAt(latest.updated_at);
      setActiveSampleId(latest.samples?.[0]?.sample_id ?? null);
      setPreview(null);
      setPreviewError("");
      setPreviewNonce((value) => value + 1);
      setSelectedFieldKey(Object.keys(normalized.fields)[0] ?? null);
      setRowCheckState(null);
      setSourceChecks({});
      setTrial(null);
      setTrialError("");
      setRowPick(null);
      setFieldPick(null);
      setPendingSourcePick(null);
      setHighlightTarget(null);
      setPickModeState("idle");
      setSaveIssues([]);
      setSaveError("");
      setConflict(null);
      showToast("success", `已重新载入最新修订 r${latest.revision}。`);
    } catch (error) {
      setConflict((prev) =>
        prev ? { ...prev, busy: false, error: errorText(error) } : prev,
      );
    }
  }

  async function saveAsNewDraft() {
    if (!conflict || conflict.busy) return;
    if (localIssues.length > 0) {
      setConflict({
        ...conflict,
        error: `当前草稿还有 ${localIssues.length} 个校验问题，请先修正后再另存为新草稿。`,
      });
      return;
    }
    setConflict({ ...conflict, busy: true, error: "" });
    try {
      const created = await createManualDraft(nodeId);
      const updated = await updateManualDraft(created.draft_id, {
        document: ruleDocument,
        revision: created.revision,
      });
      setConflict(null);
      await queryClient.invalidateQueries({
        queryKey: ["manual-drafts", nodeId],
      });
      navigate(
        `/tasks/${encodeURIComponent(nodeId)}/manual/${encodeURIComponent(updated.draft_id)}`,
      );
    } catch (error) {
      if (error instanceof ApiError && error.code === "VALIDATION_ERROR") {
        const issues = parseApiIssues(error.details).map((issue) => ({
          path: issue.path,
          code: issue.code,
          message: issue.message,
        }));
        setSaveIssues(issues);
        setConflict((prev) =>
          prev
            ? {
                ...prev,
                busy: false,
                error: issues.length
                  ? issues.map((issue) => issue.message).join("；")
                  : error.message,
              }
            : prev,
        );
      } else {
        setConflict((prev) =>
          prev ? { ...prev, busy: false, error: errorText(error) } : prev,
        );
      }
    }
  }

  const publishPreflight = useMemo(() => {
    const blockers: ManualTrialIssue[] = [];
    const warnings: ManualTrialIssue[] = [];
    const addBlocker = (issue: Omit<ManualTrialIssue, "severity">) => {
      blockers.push({ ...issue, severity: "blocker" });
    };
    if (readOnly) {
      addBlocker({
        path: "",
        code: "READ_ONLY",
        message: "只读服务不能发布候选版本。",
      });
    }
    if (dirty) {
      addBlocker({
        path: "",
        code: "UNSAVED_CHANGES",
        message: "草稿有未保存更改；请先保存草稿并重新试跑，再发布候选。",
      });
    }
    for (const issue of localIssues) {
      addBlocker({
        path: issue.path,
        code: issue.code,
        message: issue.message,
      });
    }
    const entries = fieldEntries(ruleDocument);
    if (entries.length === 0) {
      addBlocker({
        path: "fields",
        code: "REQUIRED",
        message: "至少需要一个输出字段。",
      });
    }
    if (
      ruleDocument.record.selector === undefined ||
      !selectorText(ruleDocument.record.selector).trim()
    ) {
      addBlocker({
        path: "record.selector",
        code: "REQUIRED",
        message: "还没有设置行选择器。",
      });
    }
    for (const { key, field } of entries) {
      if (!field.sources || field.sources.length === 0) {
        addBlocker({
          path: `fields.${key}.sources`,
          code: "REQUIRED",
          message: `字段「${field.label || key}」还没有来源。`,
        });
      }
    }
    if (!activeSampleId || !preview) {
      addBlocker({
        path: "sample",
        code: "SAMPLE_REQUIRED",
        message: "需要先抓取可用样本。",
      });
    } else if (preview.sample.stale) {
      addBlocker({
        path: "sample",
        code: "SAMPLE_STALE",
        message: "当前样本已标记为旧样本，请重新抓取样本。",
      });
    }
    if (!trial) {
      addBlocker({
        path: "trial",
        code: "TRIAL_REQUIRED",
        message: "发布候选需要当前保存修订的可用试跑证据。",
      });
    } else if (trialStale) {
      addBlocker({
        path: "trial",
        code: "TRIAL_STALE",
        message: dirty
          ? "草稿有未保存修改，试跑证据需要重新试跑。"
          : "试跑证据已过期，请重新保存并试跑。",
      });
    } else {
      for (const issue of trial.blockers) blockers.push(issue);
      for (const issue of trial.warnings) warnings.push(issue);
      if (
        trial.row_count < 1 &&
        !trial.blockers.some(
          (issue) => issue.code === "NO_ROWS" || issue.code === "ZERO_ROWS",
        )
      ) {
        addBlocker({
          path: "rows",
          code: "ZERO_ROWS",
          message: "试跑没有产生任何行。",
        });
      }
      if (
        ruleDocument.advance.type !== "none" &&
        !trial.advance.verified &&
        !trial.blockers.some((issue) => issue.code.startsWith("ADVANCE_"))
      ) {
        addBlocker({
          path: "advance",
          code: "ADVANCE_FAILED",
          message: "翻页试跑尚未通过。",
        });
      }
    }
    const dedupe = (issues: ManualTrialIssue[]): ManualTrialIssue[] => {
      const seen = new Set<string>();
      return issues.filter((issue) => {
        const key = `${issue.path}|${issue.code}|${issue.message}`;
        if (seen.has(key)) return false;
        seen.add(key);
        return true;
      });
    };
    return { blockers: dedupe(blockers), warnings: dedupe(warnings) };
  }, [
    readOnly,
    dirty,
    localIssues,
    ruleDocument,
    activeSampleId,
    preview,
    trial,
    trialStale,
  ]);

  function viewYaml() {
    setResultsTab("yaml");
    requestAnimationFrame(() => {
      document
        .querySelector('[aria-label="试跑结果与检查"]')
        ?.scrollIntoView?.({ block: "end" });
    });
  }

  const saveStatus = conflict
    ? { label: "存在修订冲突", tone: "warning" as const }
    : dirty
      ? { label: "有未保存更改", tone: "warning" as const }
      : { label: "已保存", tone: "success" as const };

  const rowSelector = ruleDocument.record.selector;
  const previewMenu = rowPick ? (
    <div
      role="group"
      aria-label="行选择候选"
      className="space-y-2 rounded-control border border-accent/30 bg-accent-soft/30 p-2.5 text-xs"
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="font-medium text-ink">点选候选行选择器</p>
          <code className="mt-0.5 block break-all font-mono text-[11px] text-ink-2">
            {rowPick.selector}
          </code>
          {rowPick.busy ? (
            <p className="mt-1 text-[11px] text-ink-3" role="status">
              正在服务端校验命中行数与样例…
            </p>
          ) : rowPick.check?.error ? (
            <p className="mt-1 text-[11px] text-danger" role="alert">
              {rowPick.check.error}
            </p>
          ) : rowPick.check?.result ? (
            <p className="mt-1 text-[11px] text-ink-2">
              {rowPick.check.result.row_count >= 1
                ? `命中 ${rowPick.check.result.row_count} 行，确认后作为行边界。`
                : "没有匹配到任何行，不能确认；请重新点选或改用手工输入选择器。"}
              {rowPick.check.result.rows_truncated ? "（仅预览前 10 行）" : ""}
            </p>
          ) : null}
        </div>
        <Button size="sm" variant="ghost" onClick={cancelRowPick}>
          <X size={13} aria-hidden="true" />
          取消
        </Button>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button
          size="sm"
          variant="primary"
          disabled={
            readOnly ||
            rowPick.busy ||
            !rowPick.check?.result ||
            rowPick.check.result.row_count < 1
          }
          onClick={confirmRowPick}
        >
          <Check size={13} aria-hidden="true" />
          采用为行选择器
        </Button>
        <span className="text-[11px] text-ink-3">
          也可以在左侧行边界卡直接修改选择器后点击「校验」。
        </span>
      </div>
    </div>
  ) : fieldPick ? (
    <ManualPickMenu
      key={`${fieldPick.selector}-${fieldPick.rowIndex}`}
      pick={fieldPick}
      hasCurrentField={Boolean(
        selectedFieldKey && ruleDocument.fields[selectedFieldKey],
      )}
      currentFieldLabel={
        selectedFieldKey && ruleDocument.fields[selectedFieldKey]
          ? ruleDocument.fields[selectedFieldKey].label || selectedFieldKey
          : ""
      }
      currentFieldSourceCount={
        selectedFieldKey && ruleDocument.fields[selectedFieldKey]
          ? ruleDocument.fields[selectedFieldKey].sources.length
          : 0
      }
      pending={
        pendingSourcePick
          ? {
              choiceLabel: pendingSourcePick.choiceLabel,
              onReplace: () =>
                applySourceToField(
                  pendingSourcePick.fieldKey,
                  "replace",
                  pendingSourcePick.source,
                  pendingSourcePick.addTrim,
                ),
              onAppend: () =>
                applySourceToField(
                  pendingSourcePick.fieldKey,
                  "append",
                  pendingSourcePick.source,
                  pendingSourcePick.addTrim,
                ),
              onBack: () => setPendingSourcePick(null),
            }
          : null
      }
      onChoose={handlePickChoice}
      onCancel={cancelFieldPick}
    />
  ) : undefined;

  const blueprint = (
    <ManualBlueprint
      document={ruleDocument}
      readOnly={readOnly}
      selectedFieldKey={selectedFieldKey}
      onSelectField={(key) => {
        setSelectedFieldKey(key);
        setNarrowPane("field");
      }}
      updateDocument={changeDocument}
      onAddField={handleAddField}
      onMoveField={handleMoveField}
      onRequestRemoveField={requestRemoveField}
      onCheckRow={() => void handleCheckRow()}
      onStartRowPick={() => handleSetPickMode(pickMode === "row" ? "idle" : "row")}
      rowPickActive={pickMode === "row" || Boolean(rowPick)}
      rowCheckState={activeRowCheck}
      rowSignature={rowSignature}
      localIssues={allIssues}
      trial={trial}
      trialStale={trialStale}
      onStartAdvancePick={() =>
        handleSetPickMode(pickMode === "advance" ? "idle" : "advance")
      }
      advancePickActive={pickMode === "advance"}
      canPickAdvance={Boolean(preview) && !readOnly}
      onVerifyAdvance={() => void runTrial(true)}
      verifyAdvanceBusy={trialBusy === "advance"}
    />
  );

  const fieldPanel = (
    <ManualFieldPanel
      document={ruleDocument}
      selectedFieldKey={selectedFieldKey}
      readOnly={readOnly}
      updateDocument={changeDocument}
      localIssues={allIssues}
      sourceChecks={activeSourceChecks}
      onCheckSource={handleCheckSource}
      onLocateSource={handleLocateSource}
      onRequestRemoveSource={requestRemoveSource}
    />
  );

  const previewPanel = (
    <ManualPreview
      readOnly={readOnly}
      preview={preview}
      previewLoading={previewLoading}
      previewError={previewError}
      onRetryPreview={() => {
        setPreviewError("");
        setPreviewNonce((value) => value + 1);
      }}
      pickMode={pickMode}
      onSetPickMode={handleSetPickMode}
      rowSelector={rowSelector}
      fieldSelector={highlightFieldSelector}
      onPickerMessage={handlePickerMessage}
      menu={previewMenu}
      footer={
        preview
          ? `预览按 ${preview.preview.viewport_width || 1280}px 逻辑宽度渲染，可在「适应宽度 / 100%」间切换；不加载站点脚本与外部字体，点选只高亮与上报。`
          : "预览加载后会在沙箱 iframe 中展示；站内脚本、表单与外部样式表链接全部移除。"
      }
    />
  );

  const narrowItems = [
    { key: "blueprint" as const, label: "字段蓝图" },
    { key: "field" as const, label: "当前字段" },
    { key: "preview" as const, label: "样本预览" },
  ];

  return (
    <div className="flex min-h-0 flex-col gap-3">
      <header className="flex flex-wrap items-start justify-between gap-3 rounded-panel border border-line bg-surface px-4 py-3">
        <div className="min-w-0 space-y-1.5">
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <Link
              className="inline-flex items-center gap-1 font-medium text-ink-3 hover:text-accent"
              to={`/workbench/tasks/${encodeURIComponent(nodeId)}?view=rules`}
            >
              <ArrowLeft size={14} aria-hidden="true" />
              返回任务规则
            </Link>
            <span className="text-line-strong" aria-hidden="true">
              ·
            </span>
            <span className="max-w-[320px] truncate text-ink-3" title={taskName}>
              {taskName}
            </span>
            <span className="text-line-strong" aria-hidden="true">
              ·
            </span>
            <span className="font-mono text-[11px] text-ink-3" title={draftId}>
              {draftId}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-lg leading-6 font-semibold text-ink">通用采集</h1>
            <Badge tone={saveStatus.tone} dot={false}>
              {saveStatus.label}
            </Badge>
            <span className="text-[11px] text-ink-3">
              {`修订 r${revision} · 基线 ${initialDraft.base_version || "—"} · 更新于 ${formatTime(updatedAt)}`}
            </span>
            {initialDraft.rule_id ? (
              <span className="font-mono text-[11px] text-ink-3">
                规则 {initialDraft.rule_id}
              </span>
            ) : null}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            variant="secondary"
            onClick={viewYaml}
            title="查看当前草稿的只读规则 YAML"
          >
            <FileCode2 size={13} aria-hidden="true" />
            查看 YAML
          </Button>
          <Button
            size="sm"
            variant="secondary"
            disabled={readOnly || saveBusy || Boolean(trialBusy)}
            title={readOnly ? "只读服务不能保存草稿" : "保存草稿（Ctrl/Cmd+S）"}
            onClick={() => void handleSave()}
          >
            <Save size={13} aria-hidden="true" />
            {saveBusy ? "保存中…" : "保存草稿"}
          </Button>
          <Button
            id="manual-publish-button"
            size="sm"
            variant="primary"
            disabled={readOnly}
            title={
              readOnly
                ? "只读服务不能发布候选版本"
                : "检查输出列与证据并保存候选版本（不静默保存草稿）"
            }
            onClick={() => setPublishOpen(true)}
          >
            保存候选版本
          </Button>
        </div>
      </header>

      <ManualSampleBar
        readOnly={readOnly}
        taskEntryUrl={taskEntryUrl}
        sampleUrl={sampleUrl}
        onSampleUrlChange={setSampleUrl}
        engine={ruleDocument.fetch.engine}
        onEngineChange={handleEngineChange}
        busy={sampleBusy}
        onFetch={() => void handleFetchSample()}
        preview={preview}
        error={sampleError}
        hasPreviousSample={Boolean(preview)}
      />

      {readOnly ? (
        <InlineNotice tone="info" title="只读服务">
          可以查看草稿内容、样本预览与规则
          YAML，不能抓取样本、保存草稿、试跑或发布候选版本。
        </InlineNotice>
      ) : null}

      {saveError || saveIssues.length > 0 ? (
        <div className="rounded-panel border border-danger/25 bg-danger-soft px-3 py-2 text-xs leading-5 text-danger">
          <p className="font-medium">{saveError || "草稿校验未通过"}</p>
          {allIssues.length > 0 ? (
            <ul className="mt-1 space-y-1">
              {allIssues.slice(0, 4).map((issue, index) => (
                <li
                  key={`${issue.path}-${issue.code}-${index}`}
                  className="flex flex-wrap items-center gap-1.5"
                >
                  <span>{issue.message}</span>
                  <Button
                    size="sm"
                    variant="secondary"
                    className="h-7 px-2 text-[11px]"
                    onClick={() => locateIssue(issue)}
                  >
                    定位
                  </Button>
                </li>
              ))}
              {allIssues.length > 4 ? (
                <li className="text-ink-2">
                  还有 {allIssues.length - 4} 项，详见字段与处理链标红提示。
                </li>
              ) : null}
            </ul>
          ) : null}
        </div>
      ) : null}

      {isWide ? (
        <div className="min-h-[480px]">
          <SplitPane
            storageKey={`manual-editor-blueprint-${nodeId}`}
            asideLabel="调整字段蓝图宽度"
            defaultWidth={236}
            minWidth={210}
            maxWidth={320}
            minMainWidth={660}
            className="grid-rows-[minmax(0,1fr)] h-[min(60dvh,600px)] min-h-[480px] [&>div]:min-h-0 [&>div]:overflow-hidden"
            aside={blueprint}
          >
            <div className="grid h-full min-h-0 grid-cols-[minmax(280px,320px)_minmax(0,1fr)] gap-3">
              {fieldPanel}
              {previewPanel}
            </div>
          </SplitPane>
        </div>
      ) : (
        <div className="space-y-3">
          <Tabs
            size="sm"
            ariaLabel="编辑器面板"
            items={narrowItems}
            value={narrowPane}
            onChange={setNarrowPane}
          />
          <div className="min-h-[420px]">
            {narrowPane === "blueprint"
              ? blueprint
              : narrowPane === "field"
                ? fieldPanel
                : previewPanel}
          </div>
        </div>
      )}

      <ManualResultsPanel
        document={ruleDocument}
        draftId={draftId}
        trial={trial}
        trialStale={trialStale}
        dirty={dirty}
        trialBusy={trialBusy}
        trialError={trialError}
        tab={resultsTab}
        onTabChange={setResultsTab}
        onLocateIssue={locateIssue}
        onSelectField={(fieldKey) => {
          setSelectedFieldKey(fieldKey);
          setNarrowPane("field");
        }}
        onVerifyAdvance={() => void runTrial(true)}
        readOnly={readOnly}
      />

      <div className="flex flex-wrap items-center gap-2">
        <Button
          size="sm"
          variant="secondary"
          disabled={
            readOnly ||
            Boolean(trialBusy) ||
            !activeSampleId ||
            !preview ||
            Boolean(preview?.sample.stale)
          }
          title={
            dirty
              ? "草稿有未保存修改；点击会先按修订校验保存，再基于新修订试跑当前页"
              : !preview
                ? "请先抓取样本"
                : "对已保存修订试跑当前样本页（不发站点请求）"
          }
          onClick={() => void runTrial(false)}
        >
          {trialBusy === "page" ? "正在试跑当前页…" : "试跑当前页"}
        </Button>
        {ruleDocument.advance.type !== "none" ? (
          <Button
            size="sm"
            variant="secondary"
            disabled={
              readOnly ||
              Boolean(trialBusy) ||
              !activeSampleId ||
              !preview ||
              Boolean(preview?.sample.stale)
            }
            title="用当前保存修订实际请求后续页面并记录翻页证据"
            onClick={() => void runTrial(true)}
          >
            {trialBusy === "advance" ? "正在验证翻页…" : "验证翻页"}
          </Button>
        ) : null}
        <span className="text-[11px] leading-4 text-ink-3">
          {dirty
            ? "试跑或验证翻页会先带修订校验保存草稿，再基于返回修订求值；修订冲突会停止并打开冲突处理。"
            : "试跑当前页不发站点请求；验证翻页最多请求首页＋2 页、100 行、30 秒。"}
        </span>
      </div>
      {trialError ? (
        <InlineNotice tone="danger" title="试跑或翻页验证未完成">
          {trialError}
        </InlineNotice>
      ) : null}

      <ManualPublishDialog
        open={publishOpen}
        onOpenChange={setPublishOpen}
        nodeId={nodeId}
        draftId={draftId}
        document={ruleDocument}
        trial={trial}
        trialStale={trialStale}
        dirty={dirty}
        readOnly={readOnly}
        revision={revision}
        preflightBlockers={publishPreflight.blockers}
        preflightWarnings={publishPreflight.warnings}
        onLocate={(issue) => {
          locateIssue(issue);
          setPublishOpen(false);
        }}
        onPublished={(result) => {
          showToast(
            "success",
            result.deduped
              ? `候选版本已存在：${result.rule_version}（去重）。`
              : `已生成候选版本 ${result.rule_version}。`,
          );
          void queryClient.invalidateQueries({
            queryKey: ["workbench-task-rules", nodeId],
          });
          void queryClient.invalidateQueries({
            queryKey: ["manual-drafts", nodeId],
          });
        }}
      />

      <ManualConflictDialog
        open={Boolean(conflict)}
        currentRevision={conflict?.currentRevision ?? revision}
        busy={Boolean(conflict?.busy)}
        error={conflict?.error ?? ""}
        onCancel={() => {
          if (!conflict?.busy) setConflict(null);
        }}
        onReload={() => void reloadConflict()}
        onSaveAsNew={() => void saveAsNewDraft()}
      />

      <ConfirmActionDialog
        open={Boolean(confirmAction)}
        title={confirmAction?.title ?? ""}
        description={confirmAction?.description ?? ""}
        consequence={confirmAction?.consequence ?? ""}
        confirmLabel={confirmAction?.confirmLabel ?? "确认"}
        tone={confirmAction?.tone ?? "warning"}
        onOpenChange={(open) => {
          if (!open) setConfirmAction(null);
        }}
        onConfirm={() => confirmAction?.onConfirm()}
      />

      <ConfirmActionDialog
        open={Boolean(leaveHref)}
        title="离开编辑器？"
        description="草稿有未保存的更改；离开后这些修改会丢失。"
        consequence="已保存的修订和已发布候选不受影响；你也可以留在页面继续编辑并保存草稿。"
        confirmLabel="放弃修改并离开"
        tone="danger"
        onOpenChange={(open) => {
          if (!open) setLeaveHref(null);
        }}
        onConfirm={() => {
          const href = leaveHref;
          setLeaveHref(null);
          if (href) navigate(href);
        }}
      />

      <Toast toast={toast} onDismiss={dismissToast} />
    </div>
  );
}

function sourceTextValue(selector: ManualSelectorValue): string {
  return selectorText(selector);
}
