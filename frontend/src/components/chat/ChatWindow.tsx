import { useEffect, useRef, type RefObject } from "react";
import { MessageCircle } from "lucide-react";
import ChatHeader from "./ChatHeader";
import ChatBubble from "./ChatBubble";
import ChatInput from "./ChatInput";
import { useChatStore } from "../../store/chatStore";

export default function ChatWindow({
  collapsed,
  setCollapsed,
  inputRef,
}: {
  collapsed: boolean;
  inputRef?: RefObject<HTMLTextAreaElement | null>;
  setCollapsed: (value: boolean) => void;
}) {
  const messages = useChatStore((state) => state.messages);
  const epoch = useChatStore((state) => state.epoch);
  const list = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (list.current) list.current.scrollTop = list.current.scrollHeight;
  }, [messages, collapsed]);

  return (
    <div className={`chatContainer${collapsed ? " collapsed" : ""}`}>
      {!collapsed && (
        <ChatHeader collapsed={collapsed} toggle={() => setCollapsed(!collapsed)} />
      )}

      <div
        hidden={collapsed}
        className="chatMessages"
        ref={list}
        aria-label="课程问答记录"
        aria-live="polite"
      >
        {messages.length === 0 ? (
          <div className="emptyChat">
            <span className="emptyIcon">
              <MessageCircle size={22} />
            </span>
            <h3>有疑问，就在这里提问</h3>
            <p>
              加载课程后可随时追问。
              <br />
              点击大纲或正文标题，即可锁定章节范围。
            </p>
          </div>
        ) : (
          messages.map((message, index) => (
            <ChatBubble
              key={`${epoch}-${message.chatId ?? index}-${message.role}`}
              {...message}
            />
          ))
        )}
      </div>
      <ChatInput key={epoch} hidden={collapsed} inputRef={inputRef} />
    </div>
  );
}
