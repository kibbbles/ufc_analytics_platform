import { useContext } from 'react'
import { CalculatorContext, type CalculatorContextValue } from '@store/calculatorContextValue'

export function useCalculator(): CalculatorContextValue {
  const ctx = useContext(CalculatorContext)
  if (!ctx) throw new Error('useCalculator must be used inside <CalculatorProvider>')
  return ctx
}
