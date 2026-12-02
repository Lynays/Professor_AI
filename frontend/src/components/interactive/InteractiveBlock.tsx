import { useState } from "react";
import {
  ArrowDown,
  BarChart3,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Code2,
  GitBranch,
  HelpCircle,
  Layers,
  ListChecks,
  RotateCcw,
  XCircle,
} from "lucide-react";
import EllipseExperiment from "./EllipseExperiment";
import type { VisualBlock } from "./visualContext";
import InlineMarkdown from "./InlineMarkdown";
import {
  parseInteractiveBlock,
  type BarsBlockData,
  type CompareBlockData,
  type FlowBlockData,
  type QuizBlockData,
  type StepperBlockData,
} from "./types";

function FlowView({ data }: { data: FlowBlockData }) {
  const hasAnyDetail = data.steps.some((step) => Boolean(step.detail));
  const [activeIndex, setActiveIndex] = useState<number | null>(
    hasAnyDetail ? 0 : null,
  );
  const current = activeIndex !== null ? data.steps[activeIndex] : null;

  return (
    <div className="interactiveCard interactiveFlowCard" data-interactive-type="flow">
      <div className="interactiveCardHeader">
        <span className="interactiveBadge">
          <GitBranch size={13} />
          <span>流程链路</span>
        </span>
        {data.title && <h4 className="interactiveTitle">{data.title}</h4>}
        {hasAnyDetail && (
          <div className="interactiveHeaderControls">
            <button
              type="button"
              className="interactiveMiniBtn"
              aria-label="上一步"
              disabled={activeIndex === null || activeIndex <= 0}
              onClick={() =>
                setActiveIndex((prev) => (prev === null ? 0 : Math.max(0, prev - 1)))
              }
            >
              <ChevronLeft size={14} />
            </button>
            <span className="interactiveStepCounter">
              {(activeIndex ?? 0) + 1} / {data.steps.length}
            </span>
            <button
              type="button"
              className="interactiveMiniBtn"
              aria-label="下一步"
              disabled={activeIndex !== null && activeIndex >= data.steps.length - 1}
              onClick={() =>
                setActiveIndex((prev) =>
                  prev === null ? 0 : Math.min(data.steps.length - 1, prev + 1),
                )
              }
            >
              <ChevronRight size={14} />
            </button>
          </div>
        )}
      </div>

      <div className="interactiveFlowList" role="list">
        {data.steps.map((step, index) => {
          const isActive = activeIndex === index;
          return (
            <div key={`${step.label}-${index}`} className="interactiveFlowRow" role="listitem">
              <button
                type="button"
                className={`interactiveFlowNode${isActive ? " isActive" : ""}${step.detail ? " hasDetail" : ""}`}
                aria-pressed={isActive}
                onClick={() =>
                  setActiveIndex((prev) => (prev === index ? null : index))
                }
              >
                {step.badge && (
                  <span className="interactiveFlowBadge">{step.badge}</span>
                )}
                <span className="interactiveFlowLabel">
                  <InlineMarkdown inline>{step.label}</InlineMarkdown>
                </span>
              </button>
              {isActive && step.detail && (
                <div className="interactiveFlowDetail">
                  <InlineMarkdown>{step.detail}</InlineMarkdown>
                </div>
              )}
              {index < data.steps.length - 1 && (
                <span className="interactiveFlowArrow" aria-hidden="true">
                  <ArrowDown size={14} />
                </span>
              )}
            </div>
          );
        })}
      </div>

      {!current?.detail && data.caption && (
        <p className="interactiveCaption">{data.caption}</p>
      )}
    </div>
  );
}

function BarsView({ data }: { data: BarsBlockData }) {
  const [selected, setSelected] = useState<number | null>(null);

  return (
    <div className="interactiveCard interactiveBarsCard" data-interactive-type="bars">
      <div className="interactiveCardHeader">
        <span className="interactiveBadge">
          <BarChart3 size={13} />
          <span>条目对照</span>
        </span>
        {data.title && <h4 className="interactiveTitle">{data.title}</h4>}
      </div>

      <div className="interactiveBarsList">
        {data.items.map((item, index) => {
          const isOpen = selected === index;
          const clickable = Boolean(item.detail);
          return (
            <div
              key={`${item.label}-${index}`}
              className={`interactiveBarItem${isOpen ? " isOpen" : ""}`}
            >
              <button
                type="button"
                className={`interactiveBarTrigger${clickable ? " isClickable" : ""}`}
                aria-expanded={clickable ? isOpen : undefined}
                onClick={() => {
                  if (!clickable) return;
                  setSelected((prev) => (prev === index ? null : index));
                }}
              >
                <div className="interactiveBarTop">
                  <span className="interactiveBarLabel">
                    <InlineMarkdown inline>{item.label}</InlineMarkdown>
                  </span>
                  {item.level && (
                    <span className="interactiveBarLevel">{item.level}</span>
                  )}
                </div>
                {item.value !== undefined && <div
                  className="interactiveBarTrack"
                  role="progressbar"
                  aria-valuenow={item.value}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-label={item.label}
                >
                  <div
                    className="interactiveBarFill"
                    style={{ width: `${item.value}%` }}
                  />
                </div>}
                {item.description && (
                  <div className="interactiveBarDesc">
                    <InlineMarkdown inline>{item.description}</InlineMarkdown>
                  </div>
                )}
              </button>
              {isOpen && item.detail && (
                <div className="interactiveBarDetail">
                  <InlineMarkdown>{item.detail}</InlineMarkdown>
                </div>
              )}
            </div>
          );
        })}
      </div>

      {data.caption && <p className="interactiveCaption">{data.caption}</p>}
    </div>
  );
}

function CompareView({ data }: { data: CompareBlockData }) {
  const [activeKey, setActiveKey] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState(0);

  let selectedDetail: { title: string; detail: string } | null = null;
  if (data.groups && activeKey) {
    for (let gi = 0; gi < data.groups.length; gi += 1) {
      const group = data.groups[gi];
      if (activeKey === `g-${gi}-shared` && group.sharedDetail) {
        selectedDetail = {
          title: `${group.title} · ${group.shared || "共享资源"}`,
          detail: group.sharedDetail,
        };
      }
      group.items.forEach((item, ii) => {
        if (activeKey === `g-${gi}-i-${ii}` && item.detail) {
          selectedDetail = {
            title: `${group.title} · ${item.label}`,
            detail: item.detail,
          };
        }
      });
    }
  }

  return (
    <div className="interactiveCard interactiveCompareCard" data-interactive-type="compare">
      <div className="interactiveCardHeader">
        <span className="interactiveBadge">
          <Layers size={13} />
          <span>结构对比</span>
        </span>
        {data.title && <h4 className="interactiveTitle">{data.title}</h4>}
      </div>

      {data.groups && data.groups.length > 0 && (
        <div className="interactiveArchGrid">
          {data.groups.map((group, gi) => (
            <div key={`${group.title}-${gi}`} className="interactiveArchGroup">
              <div className="interactiveArchGroupHeader">
                <strong className="interactiveArchGroupTitle">
                  <InlineMarkdown inline>{group.title}</InlineMarkdown>
                </strong>
                {group.subtitle && (
                  <span className="interactiveArchGroupSub">{group.subtitle}</span>
                )}
              </div>

              <div className="interactiveArchItems">
                {group.items.map((item, ii) => {
                  const key = `g-${gi}-i-${ii}`;
                  const isActive = activeKey === key;
                  return (
                    <div key={`${item.label}-${ii}`} className="interactiveArchItemCol">
                      <button
                        type="button"
                        className={`interactiveArchItem${isActive ? " isActive" : ""}${item.detail ? " hasDetail" : ""}`}
                        aria-pressed={isActive}
                        onClick={() =>
                          setActiveKey((prev) => (prev === key ? null : key))
                        }
                      >
                        <InlineMarkdown inline>{item.label}</InlineMarkdown>
                      </button>
                      {group.shared && (
                        <span className="interactiveArchConnector" aria-hidden="true" />
                      )}
                    </div>
                  );
                })}
              </div>

              {group.shared && (
                <button
                  type="button"
                  className={`interactiveArchShared${activeKey === `g-${gi}-shared` ? " isActive" : ""}${group.sharedDetail ? " hasDetail" : ""}`}
                  aria-pressed={activeKey === `g-${gi}-shared`}
                  onClick={() =>
                    setActiveKey((prev) =>
                      prev === `g-${gi}-shared` ? null : `g-${gi}-shared`,
                    )
                  }
                >
                  <InlineMarkdown inline>{group.shared}</InlineMarkdown>
                </button>
              )}
            </div>
          ))}
        </div>
      )}

      {selectedDetail && (
        <div className="interactiveCompareDetail" role="status">
          <strong>{selectedDetail.title}</strong>
          <InlineMarkdown>{selectedDetail.detail}</InlineMarkdown>
        </div>
      )}

      {data.tabs && data.tabs.length > 0 && (
        <div className="interactiveTabsSection">
          <div className="interactiveTabBar" role="tablist">
            {data.tabs.map((tab, index) => (
              <button
                key={`${tab.label}-${index}`}
                type="button"
                role="tab"
                aria-selected={activeTab === index}
                className={`interactiveTabBtn${activeTab === index ? " isActive" : ""}`}
                onClick={() => setActiveTab(index)}
              >
                <InlineMarkdown inline>{tab.label}</InlineMarkdown>
              </button>
            ))}
          </div>
          {data.tabs[activeTab] && (
            <div className="interactiveTabPanel" role="tabpanel">
              {data.tabs[activeTab].summary && (
                <div className="interactiveTabSummary">
                  <InlineMarkdown>{data.tabs[activeTab].summary}</InlineMarkdown>
                </div>
              )}
              {data.tabs[activeTab].points.length > 0 && (
                <ul className="interactiveTabPoints">
                  {data.tabs[activeTab].points.map((point, idx) => (
                    <li key={idx}>
                      <InlineMarkdown inline>{point}</InlineMarkdown>
                    </li>
                  ))}
                </ul>
              )}
              {data.tabs[activeTab].example && (
                <div className="interactiveTabExample">
                  <span className="interactiveTabExampleTag">示例</span>
                  <InlineMarkdown>{data.tabs[activeTab].example}</InlineMarkdown>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {data.caption && <p className="interactiveCaption">{data.caption}</p>}
    </div>
  );
}

function StepperView({ data }: { data: StepperBlockData }) {
  const [stepIndex, setStepIndex] = useState(0);
  const [showAll, setShowAll] = useState(false);
  const current = data.steps[stepIndex];

  return (
    <div className="interactiveCard interactiveStepperCard" data-interactive-type="stepper">
      <div className="interactiveCardHeader">
        <span className="interactiveBadge">
          <ListChecks size={13} />
          <span>分步推导</span>
        </span>
        {data.title && <h4 className="interactiveTitle">{data.title}</h4>}
        <div className="interactiveHeaderControls">
          <button
            type="button"
            className="interactiveTextToggle"
            onClick={() => setShowAll((prev) => !prev)}
          >
            {showAll ? "逐步查看" : "展开全部"}
          </button>
        </div>
      </div>

      {!showAll ? (
        <>
          <div className="interactiveStepperPills" role="tablist" aria-label="推导步骤">
            {data.steps.map((step, index) => (
              <button
                key={`${step.title}-${index}`}
                type="button"
                role="tab"
                aria-selected={stepIndex === index}
                className={`interactiveStepPill${stepIndex === index ? " isActive" : ""}${index < stepIndex ? " isDone" : ""}`}
                onClick={() => setStepIndex(index)}
              >
                <span className="interactiveStepPillNum">{index + 1}</span>
                <span className="interactiveStepPillText">{step.title}</span>
              </button>
            ))}
          </div>

          <div className="interactiveStepperStage" role="tabpanel">
            <div className="interactiveStepHeading">
              <span className="interactiveStepIndex">
                步骤 {stepIndex + 1} / {data.steps.length}
              </span>
              <strong>{current.title}</strong>
            </div>
            {current.highlight && (
              <div className="interactiveStepHighlight">
                <InlineMarkdown>{current.highlight}</InlineMarkdown>
              </div>
            )}
            {current.content && (
              <div className="interactiveStepContent">
                <InlineMarkdown>{current.content}</InlineMarkdown>
              </div>
            )}
          </div>

          <div className="interactiveStepperFooter">
            <button
              type="button"
              className="interactiveActionBtn"
              disabled={stepIndex === 0}
              onClick={() => setStepIndex((prev) => Math.max(0, prev - 1))}
            >
              <ChevronLeft size={15} />
              <span>上一步</span>
            </button>
            <button
              type="button"
              className="interactiveActionBtn isPrimary"
              disabled={stepIndex >= data.steps.length - 1}
              onClick={() =>
                setStepIndex((prev) => Math.min(data.steps.length - 1, prev + 1))
              }
            >
              <span>下一步</span>
              <ChevronRight size={15} />
            </button>
          </div>
        </>
      ) : (
        <ol className="interactiveStepperAll">
          {data.steps.map((step, index) => (
            <li key={`${step.title}-${index}`} className="interactiveStepperAllItem">
              <div className="interactiveStepHeading">
                <span className="interactiveStepIndex">步骤 {index + 1}</span>
                <strong>{step.title}</strong>
              </div>
              {step.highlight && (
                <div className="interactiveStepHighlight">
                  <InlineMarkdown>{step.highlight}</InlineMarkdown>
                </div>
              )}
              {step.content && (
                <div className="interactiveStepContent">
                  <InlineMarkdown>{step.content}</InlineMarkdown>
                </div>
              )}
            </li>
          ))}
        </ol>
      )}

      {data.caption && <p className="interactiveCaption">{data.caption}</p>}
    </div>
  );
}

function QuizView({ data }: { data: QuizBlockData }) {
  const [picked, setPicked] = useState<number | null>(null);
  const answered = picked !== null && data.answer !== null;
  const isCorrect = picked === data.answer;

  return (
    <div className="interactiveCard interactiveQuizCard" data-interactive-type="quiz">
      <div className="interactiveCardHeader">
        <span className="interactiveBadge">
          <HelpCircle size={13} />
          <span>随堂检验</span>
        </span>
        {data.title && <h4 className="interactiveTitle">{data.title}</h4>}
        {answered && (
          <div className="interactiveHeaderControls">
            <button
              type="button"
              className="interactiveMiniBtn"
              aria-label="重新作答"
              title="重新作答"
              onClick={() => setPicked(null)}
            >
              <RotateCcw size={13} />
            </button>
          </div>
        )}
      </div>

      <div className="interactiveQuizQuestion">
        <InlineMarkdown>{data.question}</InlineMarkdown>
      </div>

      {data.answer === null && <p>这道题缺少可核对的答案</p>}
      <div className="interactiveQuizOptions">
        {data.options.map((option, index) => {
          const letter = String.fromCharCode(65 + index);
          const isPicked = picked === index;
          const isRightOption = index === data.answer;
          let stateClass = "";
          if (answered) {
            if (isRightOption) stateClass = " isCorrect";
            else if (isPicked) stateClass = " isWrong";
          }
          return (
            <button
              key={`${letter}-${index}`}
              type="button"
              className={`interactiveQuizOption${stateClass}`}
              aria-pressed={isPicked}
              onClick={() => setPicked(index)}
            >
              <span className="interactiveQuizLetter">{letter}</span>
              <span className="interactiveQuizOptionText">
                <InlineMarkdown inline>{option}</InlineMarkdown>
              </span>
              {answered && isRightOption && (
                <CheckCircle2 size={16} className="interactiveQuizIcon ok" />
              )}
              {answered && isPicked && !isRightOption && (
                <XCircle size={16} className="interactiveQuizIcon bad" />
              )}
            </button>
          );
        })}
      </div>

      {answered && data.answer !== null && (
        <div
          className={`interactiveQuizFeedback ${isCorrect ? "isCorrect" : "isWrong"}`}
          role="status"
        >
          <strong>{isCorrect ? "回答正确" : `正确答案是 ${String.fromCharCode(65 + data.answer)}`}</strong>
          {data.explanation && <InlineMarkdown>{data.explanation}</InlineMarkdown>}
        </div>
      )}
    </div>
  );
}

export default function InteractiveBlock({ code, block }: { code: string; block?: VisualBlock }) {
  const [showRaw, setShowRaw] = useState(false);
  const parsed = parseInteractiveBlock(code);

  if (!parsed.ok) {
    return (
      <div className="interactiveCard interactiveFallbackCard" data-interactive-fallback="true">
        <div className="interactiveCardHeader">
          <span className="interactiveBadge">交互卡片</span>
          <span className="interactiveFallbackMsg">
            内容格式有轻微偏差（{parsed.error}），已切换为原始内容查看
          </span>
          <div className="interactiveHeaderControls">
            <button
              type="button"
              className="interactiveTextToggle"
              onClick={() => setShowRaw((prev) => !prev)}
            >
              <Code2 size={13} />
              <span>{showRaw ? "收起内容" : "查看原始内容"}</span>
            </button>
          </div>
        </div>
        {showRaw && (
          <pre className="interactiveRawPre">
            <code>{code}</code>
          </pre>
        )}
      </div>
    );
  }

  switch (parsed.data.type) {
    case "experiment":
      return <EllipseExperiment block={block?.template === parsed.data.template ? block : undefined} />;
    case "flow":
      return <FlowView data={parsed.data} />;
    case "bars":
      return <BarsView data={parsed.data} />;
    case "compare":
      return <CompareView data={parsed.data} />;
    case "stepper":
      return <StepperView data={parsed.data} />;
    case "quiz":
      return <QuizView data={parsed.data} />;
  }
}
