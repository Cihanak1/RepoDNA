/**
 * Unicode-safe source range conversion between Tree-sitter UTF-8 byte offsets
 * and VS Code 0-indexed UTF-16 code unit columns (handling multibyte UTF-8,
 * Turkish/CJK/emoji surrogate pairs, and CRLF/LF line endings).
 */

export interface ZeroBasedRange {
  startLine: number;
  startCharacter: number;
  endLine: number;
  endCharacter: number;
}

/**
 * Converts a UTF-8 byte offset within a single line string into a UTF-16 code unit column.
 */
export function utf8ByteOffsetToUtf16Column(lineText: string, byteOffset: number): number {
  if (byteOffset <= 0 || !lineText) {
    return 0;
  }
  const cleanLine = lineText.endsWith('\r') ? lineText.slice(0, -1) : lineText;
  let bytesSeen = 0;
  let utf16Col = 0;

  for (const ch of cleanLine) {
    const chBytes = Buffer.byteLength(ch, 'utf8');
    if (bytesSeen + chBytes > byteOffset) {
      break;
    }
    bytesSeen += chBytes;
    utf16Col += ch.length; // 1 for BMP, 2 for surrogate pairs (emoji)
  }
  return utf16Col;
}

/**
 * Clamps 1-indexed line bounds and optional UTF-8 byte columns into a safe 0-indexed UTF-16 range.
 */
export function toSafeUtf16Range(
  documentText: string,
  lineStart1: number,
  lineEnd1: number,
  colStartBytes?: number,
  colEndBytes?: number
): ZeroBasedRange {
  const lines = documentText.replace(/\r\n/g, '\n').replace(/\r/g, '\n').split('\n');
  const maxLineIdx = Math.max(0, lines.length - 1);
  const startLine = Math.max(0, Math.min(maxLineIdx, (lineStart1 || 1) - 1));
  const endLine = Math.max(startLine, Math.min(maxLineIdx, (lineEnd1 || lineStart1 || 1) - 1));

  const startLineText = lines[startLine] ?? '';
  const endLineText = lines[endLine] ?? '';

  const startCharacter =
    colStartBytes !== undefined
      ? utf8ByteOffsetToUtf16Column(startLineText, colStartBytes)
      : 0;
  const endCharacter =
    colEndBytes !== undefined
      ? utf8ByteOffsetToUtf16Column(endLineText, colEndBytes)
      : endLineText.length;

  return {
    startLine,
    startCharacter,
    endLine,
    endCharacter: endLine === startLine ? Math.max(startCharacter, endCharacter) : endCharacter,
  };
}
