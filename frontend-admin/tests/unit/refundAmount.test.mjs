import { test } from 'node:test'
import assert from 'node:assert/strict'
import { normalizedRefundAmount, refundAmountMatches } from '../../src/utils/refundAmount.js'

test('normaliza el importe completo sin redondeos', () => {
  assert.equal(normalizedRefundAmount('0015000,5'), '15000.50')
  assert.equal(normalizedRefundAmount('15000'), '15000.00')
  assert.equal(normalizedRefundAmount('999999999999.99'), '999999999999.99')
  assert.ok(refundAmountMatches('15000.50', '15000,5'))
})

test('rechaza importes vacios, cero, exponentes, miles y exceso de decimales', () => {
  for (const value of ['', null, '0', '0.00', '-1', '1e3', '15.000,50',
    '15000.001', '1000000000000', 'Infinity', '10 000']) {
    assert.equal(normalizedRefundAmount(value), null, String(value))
    assert.equal(refundAmountMatches('15000.00', value), false)
  }
})

test('una diferencia de un centavo nunca coincide', () => {
  assert.equal(refundAmountMatches('15000.01', '15000'), false)
  assert.equal(refundAmountMatches('15000.00', '15000.01'), false)
  assert.equal(refundAmountMatches('0.00', '0.00'), false)
})
