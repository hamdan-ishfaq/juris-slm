// What was and was not checked, in plain words. The app and the start page's sample use the same text.
export function verificationText(support) {
  const checked = 'Checked: cited articles appear in the sources, and the answer is on their topic.'
  if (support?.status === 'checked' && support.statements.length) {
    const marked = support.flagged ? `${support.flagged} of ${support.statements.length} statements are marked` : 'no statement is marked'
    return `${checked} A small model also compared each statement with its cited passage: ${marked}. It misses most errors and marks some correct statements, so it does not show that the sources support the answer.`
  }
  const reason = support?.note ? ` ${support.note}` : ''
  return `${checked} Not checked: whether the sources support what it says.${reason}`
}
