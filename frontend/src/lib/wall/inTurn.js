/**
 * The saves of one field, one after the other. A field left again while its last save is on its way
 * is saved once more after it, so that nothing typed meanwhile is lost, nor filed twice.
 */
export function inTurn(save) {
  let going = false;
  let again = false;
  return async function run() {
    if (going) {
      again = true;
      return;
    }
    going = true;
    try {
      do {
        again = false;
        await save();
      } while (again);
    } finally {
      going = false;
    }
  };
}
