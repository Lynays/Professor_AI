import { useEffect, useRef, useState } from "react";
import { ArrowUp, LoaderCircle, X, BookOpen } from "lucide-react";
import type { RefObject } from "react";
import { useChatStore } from "../../store/chatStore";
import LectureService from "../../services/lectureService";
import ChatService, { chatErrorDetail } from "../../services/chatService";
import { useLectureStore } from "../../store/lectureStore";
import { usePDFStore } from "../../store/pdfStore";
import { errorMessage } from "../../api/axios";

const quickSuggestions = [
  "用直觉和生活例子再讲一遍",
  "梳理本节最容易混淆的概念",
  "出一道快测题检验我",
];

export default function ChatInput({
  inputRef,
  hidden,
}: {
  inputRef?: RefObject<HTMLTextAreaElement | null>;
  hidden?: boolean;
} = {}) {
  const pending = useChatStore((state) => state.pending);
  const messagesCount = useChatStore((state) => state.messages.length);
  const sections = useLectureStore((state) => state.sections);
  const [prompt, setPrompt] = useState("");
  const [sending, setSending] = useState(false);
  const [stale, setStale] = useState(false);
  const [error, setError] = useState("");
  const id = useLectureStore((state) => state.id);
  const status = useLectureStore((state) => state.status);
  const loading = useLectureStore((state) => state.detailLoading);
  const section = usePDFStore((state) => state.selectedSection);
  const scope = pending
    ? sections.find((item) => item.id === pending.sectionId)?.title
    : section;
  const alive = useRef(false);
  const lock = useRef(false);

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);

  const ready = Boolean(id && status === "completed" && !loading);

  async function send(override?: string) {
    const question = (override ?? prompt).trim();
    if (lock.current || !ready || !question) return;
    lock.current = true;
    setSending(true);
    setStale(false);
    setError("");
    try {
      await ChatService.ask(question);
      if (alive.current && override === undefined) setPrompt("");
    } catch (err) {
      if (alive.current) {
        const detail = chatErrorDetail(err);
        const message = detail.message ?? errorMessage(err);
        setError(message);
        setStale(
          Boolean(
            pending &&
              (detail.code === "visual_context_stale" ||
                message.startsWith("图解来源或章节已变更")),
          ),
        );
      }
    } finally {
      lock.current = false;
      if (alive.current) setSending(false);
    }
  }

  return (
    <div className="chatComposer" hidden={hidden}>
      {ready && messagesCount === 0 && !pending && (
        <div className="chatQuickPrompts">
          {quickSuggestions.map((text) => (
            <button
              key={text}
              type="button"
              className="chatQuickChip"
              disabled={sending}
              onClick={() => void send(text)}
            >
              {text}
            </button>
          ))}
        </div>
      )}

      {error && (
        <p className="notice error" role="alert">
          {error}，问题已保留，可重试。
          {stale && pending && (
            <button
              type="button"
              className="interactiveActionBtn"
              onClick={() => void LectureService.refreshVisuals()}
            >
              刷新课程图解
            </button>
          )}
        </p>
      )}

      <div className="chatComposerBox">
        <div className="scopeRow">
          <BookOpen size={13} />
          <span title={scope || "全课问答"}>{scope || "全课问答"}</span>
          {!pending && section && (
            <button
              type="button"
              className="iconButton"
              aria-label="切换为全课问答"
              disabled={sending}
              onClick={() => {
                useChatStore.getState().setRetry(null);
                usePDFStore.getState().setSection(null, "");
              }}
            >
              <X size={13} />
            </button>
          )}
        </div>

        {pending && (
          <div className="visualQuote">
            <span>{pending.summary}</span>
            <button
              type="button"
              aria-label="移除引用"
              className="iconButton"
              disabled={sending}
              onClick={() => useChatStore.getState().setPending(null)}
            >
              <X size={13} />
            </button>
          </div>
        )}

        <div className="chatInputContainer">
          <textarea
            ref={inputRef}
            aria-label="课程问题"
            className="promptInput"
            placeholder={
              ready ? "有什么想进一步理解的？" : "请先加载一节已完成的课程"
            }
            value={prompt}
            disabled={!ready}
            readOnly={sending}
            onChange={(e) => {
              useChatStore.getState().setRetry(null);
              setPrompt(e.target.value);
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                void send();
              }
            }}
          />
          <button
            type="button"
            className="sendButton"
            aria-label={sending ? "正在发送问题" : "发送问题"}
            disabled={!ready || sending || !prompt.trim()}
            onClick={() => void send()}
          >
            {sending ? <LoaderCircle className="spin" size={16} /> : <ArrowUp size={17} />}
          </button>
        </div>

        <p className="composerHint">
          {sending ? "老师正在组织回答…" : "Enter 发送 · Shift + Enter 换行"}
        </p>
      </div>
    </div>
  );
}
