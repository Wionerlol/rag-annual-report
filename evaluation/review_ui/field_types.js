'use strict';
function resolveReviewSchema(raw, root) {
  if (raw.$ref) return root.$defs[raw.$ref.split('/').pop()];
  if (raw.anyOf) {
    const variants = raw.anyOf.filter(item => item.type !== 'null');
    // Pydantic Decimal accepts a JSON string or number. Preserve the exact
    // decimal text rather than converting financial tolerances to JS Number.
    const decimalText = variants.find(item => item.type === 'string');
    const numeric = variants.some(item => item.type === 'number');
    return resolveReviewSchema(decimalText && numeric ? decimalText : variants[0], root);
  }
  return raw;
}
if (typeof module !== 'undefined') module.exports = {resolveReviewSchema};
