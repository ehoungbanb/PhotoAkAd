import { clickSelect } from './selection';

const order = ['a', 'b', 'c', 'd', 'e'];
const none = { selected: new Set<string>(), anchor: null };
const plain = { toggle: false, range: false };

describe('sélection des photos', () => {
  it('clic simple : une seule photo', () => {
    const s = clickSelect({ selected: new Set(['a', 'b']), anchor: 'a' }, order, 'c', plain);
    expect([...s.selected]).toEqual(['c']);
    expect(s.anchor).toBe('c');
  });

  it('Cmd+clic : ajoute puis retire', () => {
    let s = clickSelect(none, order, 'b', plain);
    s = clickSelect(s, order, 'd', { toggle: true, range: false });
    expect([...s.selected].sort()).toEqual(['b', 'd']);
    s = clickSelect(s, order, 'b', { toggle: true, range: false });
    expect([...s.selected]).toEqual(['d']);
  });

  it('Maj+clic : sélectionne la plage depuis l’ancre, dans les deux sens', () => {
    let s = clickSelect(none, order, 'd', plain);
    s = clickSelect(s, order, 'b', { toggle: false, range: true });
    expect([...s.selected].sort()).toEqual(['b', 'c', 'd']);
    s = clickSelect(s, order, 'e', { toggle: false, range: true });
    expect([...s.selected].sort()).toEqual(['d', 'e']);
  });
});
