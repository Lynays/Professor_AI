import { useCallback, useEffect, useRef, useState } from "react";
import { RefreshCw, Save, UserRound, Brain, LoaderCircle } from "lucide-react";
import { getProfile, updateProfile, getLearningProfile } from "../api/profile";
import type { Profile, LearningProfile } from "../api/profile";
import { useProfileStore } from "../store/profileStore";
import { errorMessage } from "../api/axios";
import PageHeader from "../components/ui/PageHeader";

const labels: Record<keyof Profile, string> = {
  nickname: "昵称",
  major: "专业",
  language: "教学语言",
  difficulty: "期望难度",
  learning_style: "学习方式",
  strengths: "擅长领域",
  weaknesses: "薄弱领域",
};

const placeholders: Record<keyof Profile, string> = {
  nickname: "希望老师怎样称呼你",
  major: "例如：计算机科学",
  language: "例如：中文",
  difficulty: "例如：大学入门",
  learning_style: "例如：先举例，再解释原理",
  strengths: "例如：数学、编程",
  weaknesses: "例如：概率与统计",
};

export default function ProfilePage() {
  const profile = useProfileStore((state) => state.profile);
  const setProfile = useProfileStore((state) => state.setProfile);
  const update = useProfileStore((state) => state.updateProfile);
  const [learning, setLearning] = useState<LearningProfile | null>(null);
  const [loading, setLoading] = useState(true);
  const [aiLoading, setAiLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [aiError, setAiError] = useState("");
  const active = useRef(false);
  const lock = useRef(false);
  const aiRevision = useRef(0);
  const manualRevision = useRef(0);

  const refreshLearning = useCallback(() => {
    const revision = ++aiRevision.current;
    return getLearningProfile()
      .then((data) => {
        if (active.current && revision === aiRevision.current) {
          setLearning(data.profile);
        }
      })
      .catch((err) => {
        if (active.current && revision === aiRevision.current) {
          setAiError(errorMessage(err));
        }
      })
      .finally(() => {
        if (active.current && revision === aiRevision.current) {
          setAiLoading(false);
        }
      });
  }, []);

  const loadProfile = useCallback(() => {
    const revision = ++manualRevision.current;
    return getProfile()
      .then((data) => {
        if (active.current && revision === manualRevision.current) {
          setProfile(data);
        }
      })
      .catch((err) => {
        if (active.current && revision === manualRevision.current) {
          setError(errorMessage(err));
        }
      })
      .finally(() => {
        if (active.current && revision === manualRevision.current) {
          setLoading(false);
        }
      });
  }, [setProfile]);

  useEffect(() => {
    const aiCounter = aiRevision;
    const manualCounter = manualRevision;
    active.current = true;
    void loadProfile();
    void refreshLearning();
    return () => {
      active.current = false;
      aiCounter.current++;
      manualCounter.current++;
    };
  }, [loadProfile, refreshLearning]);

  async function save() {
    if (!profile || lock.current || loading) return;
    lock.current = true;
    setBusy(true);
    setMessage("");
    setError("");
    try {
      await updateProfile(profile);
      if (active.current) setMessage("学习偏好已保存，将用于后续课程。");
    } catch (err) {
      if (active.current) setError(errorMessage(err));
    } finally {
      lock.current = false;
      if (active.current) setBusy(false);
    }
  }

  return (
    <main className="formPage">
      <PageHeader
        title="学习资料"
        eyebrow="LEARNER PROFILE"
        description="告诉老师你的偏好，让讲解更适合你。"
      >
        <span className="pageIcon">
          <UserRound size={22} />
        </span>
      </PageHeader>

      <div className="profileGrid">
        <section className="glassCard profileCard">
          <div className="cardHeading">
            <UserRound size={18} />
            <h2>我的学习偏好</h2>
          </div>
          <p className="muted">由你填写，用于后续课程的个性化讲解。</p>
          {loading && (
            <p className="inlineStatus" role="status">
              <LoaderCircle className="spin" size={15} />
              正在读取资料…
            </p>
          )}
          <fieldset disabled={busy || loading} className="profileFields">
            {profile &&
              (Object.keys(labels) as (keyof Profile)[]).map((key) => (
                <label key={key} htmlFor={`profile-${key}`}>
                  {labels[key]}
                  <input
                    id={`profile-${key}`}
                    placeholder={placeholders[key]}
                    value={profile[key]}
                    onChange={(e) => {
                      update({ [key]: e.target.value });
                      setMessage("");
                    }}
                  />
                </label>
              ))}
          </fieldset>
          {error && (
            <div className="notice error" role="alert">
              {error}{" "}
              {!loading && (
                <button
                  type="button"
                  className="textButton"
                  onClick={() => {
                    setLoading(true);
                    setError("");
                    void loadProfile();
                  }}
                >
                  重新读取
                </button>
              )}
            </div>
          )}
          {message && (
            <p className="notice success" role="status">
              {message}
            </p>
          )}
          <div>
            <button
              type="button"
              className="primaryButton"
              disabled={!profile || busy || loading}
              onClick={() => void save()}
            >
              {busy ? (
                <LoaderCircle className="spin" size={16} />
              ) : (
                <Save size={16} />
              )}
              {busy ? "正在保存…" : "保存学习偏好"}
            </button>
          </div>
        </section>

        <section className="glassCard profileCard">
          <div className="cardHeading">
            <Brain size={18} />
            <h2>学习画像</h2>
            <button
              type="button"
              className="iconButton"
              aria-label="刷新学习画像"
              disabled={aiLoading}
              onClick={() => {
                setAiLoading(true);
                setAiError("");
                void refreshLearning();
              }}
            >
              <RefreshCw size={16} className={aiLoading ? "spin" : ""} />
            </button>
          </div>
          <p className="muted">
            根据问答与练习证据推断，后台更新后可点击刷新。
          </p>
          {aiError && (
            <p className="notice error" role="alert">
              {aiError}
            </p>
          )}
          {aiLoading && (
            <p className="inlineStatus" role="status">
              正在读取学习画像…
            </p>
          )}
          {learning ? (
            <>
              <dl className="learningFactsGrid">
                <div className="learningFactTile">
                  <dt>建议难度</dt>
                  <dd>{learning.difficulty || "尚无证据"}</dd>
                </div>
                <div className="learningFactTile">
                  <dt>教学速度</dt>
                  <dd>{learning.teaching_speed || "尚无证据"}</dd>
                </div>
                <div className="learningFactTile">
                  <dt>学习方式</dt>
                  <dd>{learning.learning_style || "尚无证据"}</dd>
                </div>
                <div className="learningFactTile">
                  <dt>偏好案例</dt>
                  <dd>{learning.preferred_examples || "尚无证据"}</dd>
                </div>
              </dl>
              <ProfileTags title="已掌握" values={learning.mastered} tone="isMastered" />
              <ProfileTags title="待巩固" values={learning.weak} tone="isWeak" />
              <ProfileTags
                title="常见误解"
                values={learning.misconceptions}
                tone="isMisconception"
              />
            </>
          ) : (
            !aiLoading && (
              <div className="emptyState compact">
                <span className="emptyIcon">
                  <Brain size={22} />
                </span>
                <h3>画像将在学习中逐渐形成</h3>
                <p>先完成几次问答或练习，老师就能了解你的掌握情况。</p>
              </div>
            )
          )}
        </section>
      </div>
    </main>
  );
}

function ProfileTags({
  title,
  values,
  tone,
}: {
  title: string;
  values: string[];
  tone: "isMastered" | "isWeak" | "isMisconception";
}) {
  return (
    <div className="profileTagGroup">
      <h3>{title}</h3>
      <div className={`tagList ${tone}`}>
        {values.length ? (
          values.map((value, index) => (
            <span className="tag" key={index}>
              {value}
            </span>
          ))
        ) : (
          <span className="muted">尚无证据</span>
        )}
      </div>
    </div>
  );
}
