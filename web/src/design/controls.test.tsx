import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it, vi } from 'vitest'
import { Button, Choice, Popover, TextField } from './controls'

it('is a menu that needs no mouse', async () => {
  const user = userEvent.setup()
  const chosen = vi.fn()
  render(
    <Popover label="Actions" button={(opens) => <Button {...opens}>More</Button>}>
      {() => (
        <>
          <Choice onClick={() => chosen('rename')}>Rename</Choice>
          <Choice disabled>Merge</Choice>
          <TextField aria-label="Group" />
          <Choice onClick={() => chosen('delete')}>Delete</Choice>
        </>
      )}
    </Popover>,
  )
  const more = screen.getByRole('button', { name: 'More' })
  const [first, last] = ['Rename', 'Delete'].map((name) => () => screen.getByRole('button', { name }))
  more.focus()
  await user.keyboard('{ArrowDown}')
  expect(more).toHaveFocus() // Nothing is open yet.

  await user.keyboard('{Enter}{ArrowDown}')
  expect(first!()).toHaveFocus()
  await user.keyboard('{ArrowDown}')
  expect(last!()).toHaveFocus()
  await user.keyboard('{ArrowDown}')
  expect(first!()).toHaveFocus()
  await user.keyboard('{ArrowUp}{Enter}')
  expect(chosen.mock.calls).toEqual([['delete']])

  const field = screen.getByRole('textbox', { name: 'Group' })
  field.focus()
  await user.keyboard('{ArrowDown}')
  expect(field).toHaveFocus()

  more.focus()
  await user.keyboard('{ArrowUp}')
  expect(last!()).toHaveFocus()
})
