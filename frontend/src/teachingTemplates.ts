import universal from "../../shared/universal-teaching.json";

export const universalTeachingStyle = universal;
export const TEMPLATE_PREFIX = "[PROFESSORAI_TEACHING_TEMPLATE_V1]\n";

export function teachingPrompt(templateId: string, request: string): string {
  if (!templateId) return request.trim();
  const template = universalTeachingStyle;
  if (templateId !== template.id) throw new Error("教学模板不可用，请重新选择。");
  return TEMPLATE_PREFIX + JSON.stringify({
    template_id: template.id,
    template_version: template.version,
    request: request.trim(),
  });
}
