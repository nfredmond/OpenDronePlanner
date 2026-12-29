// Browser regression for an isolated synthetic library. Open an unrelated private record,
// then expand Deleted captures with one synthetic entry. Both operations must stop at consent.
(async () => {
  const find = selector => document.querySelector(selector);
  const notes = find('#capture-notes');
  const row = find('#deleted-list li');
  const assert = (ok, message) => { if (!ok) throw Error(message); };
  assert(notes && !notes.value && row?.innerText.includes('synthetic-'), 'Use an empty test report and a synthetic folder.');
  const confirm = window.confirm;
  const dialogs = [];
  const fetch = window.fetch;
  let submitted = false;
  window.fetch = (...args) => {
    if (String(args[0]).includes('processing/storage')) {
      submitted = true;
      throw Error('A declined request reached storage.');
    }
    return fetch(...args);
  };
  try {
    notes.value = 'Synthetic unsaved note';
    notes.dispatchEvent(new Event('input', {bubbles:true}));
    window.confirm = text => {
      dialogs.push(text);
      return text.startsWith('Permanently erase') && dialogs.length === 2;
    };
    row.querySelector('[data-restore]').click();
    assert(dialogs[0]?.includes('unsaved'), 'Restore must ask about edits.');
    row.querySelector('[data-erase]').click();
    assert(dialogs[2]?.includes('unsaved'), 'Erase must also ask about edits.');
    for (const line of row.querySelectorAll('small')) {
      if (/^Created |^Deleted |^ID |synthetic-/.test(line.innerText)) {
        assert(dialogs[1].includes(line.innerText), 'The selected copy must match the confirmation.');
      }
    }
    assert(/ID [a-f0-9]{8}/.test(dialogs[1]) && dialogs[1].includes('Created ') && dialogs[1].includes('Deleted '), 'Missing date or ID.');
    if (row.innerText.includes('Docker copies unknown')) {
      assert(dialogs[1].includes('Any Docker copies will stay'), 'Missing unknown copy warning.');
    }
    await new Promise(resolve => setTimeout(resolve, 400));
    assert(!submitted, 'A declined request reached storage.');
    assert(row.isConnected && notes.isConnected && notes.value === 'Synthetic unsaved note', 'The draft or entry disappeared.');
    return 'Restore and erase protected the draft and identified the selected copy.';
  } finally {
    window.confirm = confirm;
    window.fetch = fetch;
  }
})()
