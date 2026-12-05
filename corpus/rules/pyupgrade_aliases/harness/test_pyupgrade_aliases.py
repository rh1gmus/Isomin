from rl_pyupgrade_aliases.m import read, safe_read, sq


def test_it(observe, tmp_path):
    f = tmp_path / 'x.txt'
    f.write_text('hello')
    observe('read', read(str(f)))
    observe('missing', safe_read(str(tmp_path / 'nope')))
    observe('sq', [sq('a'), sq('a'), sq.cache_info().hits])
