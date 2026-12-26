只从 original_request 及独立的 additional_request 提取本次明确要求，返回 JSON。
topic 必填，写明学习主题。target_audience、teaching_style、depth 分别记录用户明说的受众或基础、授课方式和深度，未指定时各填空字符串 ""。special_requirements 只列其他明确限制，未指定填 []。尽量沿用原话，不要重复全文。
例如仅给主题时，除 topic 外三个字符串都留空，要求列表为空。明确指定研究生程度时，把“研究生程度”记入 depth，不据此推断学历或已经掌握的内容。

下方画像只作参考。user_preferences 是明确保存的偏好，evidence_based_profile 是历史推断。当前原话优先于保存的偏好，明确偏好优先于推测。不得将画像、模板默认背景或推测填成本次要求，或将课程设定当作掌握证据。

{student_profile}
