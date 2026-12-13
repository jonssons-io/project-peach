// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { tk } from '@/test/tk'
import { Field } from './Field'

afterEach(cleanup)

function renderField(props: Partial<Parameters<typeof Field>[0]> = {}) {
  render(
    <Field
      label="Portioner"
      {...props}
    >
      {(control) => <input {...control} />}
    </Field>
  )
  return screen.getByRole('textbox')
}

describe('Field', () => {
  it('labels the control and describes it with the assistive text', () => {
    const input = renderField({
      assistiveText: 'Till en vanlig middag'
    })
    expect(screen.getByLabelText('Portioner')).toBe(input)
    expect(input.getAttribute('aria-describedby')).toBe(
      screen.getByText('Till en vanlig middag').id
    )
    expect(input.getAttribute('aria-invalid')).toBeNull()
  })

  it('replaces the assistive text with the error', () => {
    const input = renderField({
      assistiveText: 'Till en vanlig middag',
      error: 'Fyll i ett värde.'
    })
    expect(screen.queryByText('Till en vanlig middag')).toBeNull()
    expect(input.getAttribute('aria-describedby')).toBe(
      screen.getByText('Fyll i ett värde.').id
    )
    expect(input.getAttribute('aria-invalid')).toBe('true')
  })

  it('marks a required field with * right after the label', () => {
    const input = renderField({
      required: true
    })
    expect(
      screen.getByText('Portioner', {
        selector: 'label'
      }).textContent
    ).toBe('Portioner*')
    expect(input.getAttribute('aria-required')).toBe('true')
  })

  it('shows the info text when the info icon is tapped', async () => {
    // Radix measures the tooltip; jsdom has no ResizeObserver.
    globalThis.ResizeObserver ??= class {
      observe() {}
      unobserve() {}
      disconnect() {}
    }
    renderField({
      info: 'Antal portioner'
    })
    fireEvent.click(
      screen.getByRole('button', {
        name: tk('form.moreAbout', {
          label: 'Portioner'
        })
      })
    )
    expect(
      (await screen.findAllByText('Antal portioner')).length
    ).toBeGreaterThan(0)
  })
})
