import grammar from "../../../tests/fixtures/experiment-grammar.json";
import {useLectureStore} from "../store/lectureStore";
import MarkdownViewer from "../components/markdown/MarkdownViewer";
import {act, fireEvent, render, screen} from "@testing-library/react";
import {expect, it, vi} from "vitest";
import ChatBubble from "../components/chat/ChatBubble";
import {messagesFor} from "../store/chatStore";
import InteractiveVisual from "../components/interactive/InteractiveVisual";
import {CiteVisual, ellipse, validFrame, type Selection, type VisualBlock, type Reference} from "../components/interactive/visualContext";
import cases from "../../../tests/fixtures/visual-markdown.json";
import readings from "../../../tests/fixtures/ellipse-readings.json";
import frames from "../../../tests/fixtures/visual-states.json";

it.each(frames)("前后端快照契约 $name", c => expect(validFrame(c.state)).toBe(c.valid));

it.each(cases)("源码范围与服务端匹配 · $name", c => {
  const blocks = c.blocks.map(([start,end,kind,section], i) => ({
    source:{kind:"assistant",chat_id:12,block_id:"block-"+i}, start_line:start, end_line:end, kind,
    section_id:section || null, template:kind === "block" ? "ellipse-rectangle-v1" : null,
  })) as VisualBlock[];
  const cite = vi.fn();
  render(<CiteVisual.Provider value={cite}><ChatBubble role="assistant" content={c.markdown} blocks={blocks}/></CiteVisual.Provider>);
  expect(screen.queryAllByText("刷新课程以定位此图")).toHaveLength(0);
  const actions = screen.getAllByRole("button",{name:"解释当前结果"});
  expect(actions).toHaveLength(blocks.length);
  const iframes = Array.from(document.querySelectorAll("iframe"));
  actions.forEach((button, index) => {
    if (blocks[index].kind === "visual") {
      const iframe = iframes.shift()!;
      const id = JSON.parse(iframe.srcdoc.match(/var ID = ("[^"]+");/)![1]);
      act(() => window.dispatchEvent(new MessageEvent("message", {source:iframe.contentWindow,
        data:{id, type:"professor-viz-state", seq:1, state:{summary:"帧",params:{},metrics:{}}}})));
    }
    fireEvent.click(button);
    expect(cite).toHaveBeenLastCalledWith(expect.objectContaining({sectionId:blocks[index].section_id,
      context:expect.objectContaining({source:blocks[index].source})}));
  });
});

it("只引用当前 iframe 更新的有效帧；错误与重置立即使旧读数失效", () => {
  const cite = vi.fn<(ref: Reference) => void>();
  const block: VisualBlock = {source:{kind:"lecture",block_id:"test"},section_id:3,start_line:1,end_line:3,kind:"visual",template:null};
  render(<CiteVisual.Provider value={cite}><InteractiveVisual block={block} code="<p>实验</p>"/></CiteVisual.Provider>);
  const frame = () => screen.getByTitle("交互图解") as HTMLIFrameElement;
  function sender() {
    const iframe = frame(), id = JSON.parse(iframe.srcdoc.match(/var ID = ("[^"]+");/)![1]);
    const source = iframe.contentWindow;
    return (seq:number, summary:unknown, type="professor-viz-state") => act(() =>
      window.dispatchEvent(new MessageEvent("message",{source,data:{id,type,seq,state:{summary,params:{},metrics:{}}}})));
  }
  const button = screen.getByRole("button",{name:"解释当前结果"}) as HTMLButtonElement;
  const send = sender();
  expect(button.disabled).toBe(true);
  send(1,"第一步"); fireEvent.click(button); send(1,"重复序号"); fireEvent.click(button);
  expect(cite.mock.calls.map(([ref])=>ref.summary)).toEqual(["第一步","第一步"]);
  send(2,null); expect(button.disabled).toBe(true);
  send(3,"第三步"); expect(button.disabled).toBe(false);
  send(4,"","professor-viz-error"); expect(button.disabled).toBe(true);
  fireEvent.click(screen.getByRole("button",{name:"重置交互状态"}));
  send(5,"来自旧实例"); expect(button.disabled).toBe(true);
  sender()(1,"新帧"); fireEvent.click(button);
  expect(cite.mock.calls.at(-1)?.[0].summary).toBe("新帧");
});


it.each(readings)("椭圆两端按同一组样例复算 $selection", c => {
  const {x, y, area} = ellipse(c.selection as Selection);
  expect([x, y, area].map(value => value.toFixed(3))).toEqual(c.display);
});

it("同摘要的历史引用分别回放当时的数组", () => {
  const summary = "第一次比较，交换前";
  const messages = [[4,2,5],[9,3,7]].map((array, i) => ({
    role:"user" as const, content:"为什么？", chatId:i+1, summary,
    snapshot:{version:1 as const, kind:"sandbox_state" as const, source:{kind:"lecture" as const,block_id:"demo"},
      summary,state:{summary,params:{array,positions:[1,2]},metrics:{step:1}}}
  }));
  render(<>{messages.map(message => <ChatBubble key={message.chatId} {...message}/>)}</>);
  const toggles = screen.getAllByText("查看当时读数");
  expect(toggles).toHaveLength(2);
  toggles.forEach(el => fireEvent.click(el));
  expect(screen.getByText("[4, 2, 5]")).toBeTruthy();
  expect(screen.getByText("[9, 3, 7]")).toBeTruthy();
});

it("只有摘要的旧引用与普通历史都可阅读", () => {
  const pairs = [
    {chat_id:1,question:"旧问题",answer:"旧回答",visual_context:{summary:"仅存的摘要"}},
    {chat_id:2,question:"普通问题",answer:"普通回答"},
  ];
  render(<>{pairs.flatMap(pair => messagesFor(pair)).map(message =>
    <ChatBubble key={`${message.chatId}-${message.role}`} {...message}/>)}</>);
  expect(screen.getByText("仅存的摘要")).toBeTruthy();
  expect(screen.getByText("普通回答")).toBeTruthy();
  expect(screen.queryByText("查看当时读数")).toBeNull();
});

it.each(grammar)("模板围栏在讲义和回答中均按相同规则接受 $code", c => {
  const content = "~~~interactive-block\n"+c.code+"\n~~~";
  const source = {kind:"lecture" as const,block_id:"native"};
  const block: VisualBlock = {source,start_line:1,end_line:3,section_id:null,kind:"block",
    template:c.valid ? "ellipse-rectangle-v1" : null};
  useLectureStore.getState().setLecture(1,"讲义",content,[],"completed",[block]);
  const cite = vi.fn();
  render(<CiteVisual.Provider value={cite}><MarkdownViewer/><ChatBubble role="assistant"
    blocks={[{...block,source:{kind:"assistant",block_id:"reply",chat_id:2}}]} content={content}/></CiteVisual.Provider>);
  const actions = screen.queryAllByRole("button",{name:"解释当前结果"});
  expect(actions).toHaveLength(c.valid ? 2 : 0);
  for (const [i, action] of actions.entries()) {
    fireEvent.click(action);
    expect(cite).toHaveBeenLastCalledWith(expect.objectContaining({context:expect.objectContaining({
      kind:"template",source:i===0 ? source : {kind:"assistant",block_id:"reply",chat_id:2}})}));
  }
});
