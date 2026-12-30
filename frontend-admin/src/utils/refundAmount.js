// Importes exactos en COP: ningún cálculo o comparación usa Number.
export function normalizedRefundAmount(value) {
  const text = String(value ?? '').trim().replace(',', '.')
  if (!/^[0-9]{1,12}(?:\.[0-9]{1,2})?$/.test(text)) return null
  const [integer, fraction = ''] = text.split('.')
  const clean = integer.replace(/^0+(?=[0-9])/, '')
  const decimal = fraction.padEnd(2, '0')
  if (clean === '0' && decimal === '00') return null
  return `${clean}.${decimal}`
}

export function refundAmountMatches(expected, entered) {
  const amount = normalizedRefundAmount(entered)
  return amount !== null && amount === normalizedRefundAmount(expected)
}
