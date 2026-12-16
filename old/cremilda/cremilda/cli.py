import inspect
import sys

import click

from .compiler import transpile, compile_module
from .compiler import SemanticError


@click.command(name='cremilda')
@click.argument('file', type=click.Path('r'))
@click.option('--output', '-o', type=click.File('w', lazy=True), help='output file')
@click.option('--run', '-r', help='execute instead of compiling', is_flag=True)
def cremilda(file, output, run):
    """
    Compiles input FILE and dumps result to stdout or the given output file.
    """

    try:
        with click.open_file(file, 'r') as F:
            source = F.read()

        if run:
            mod = compile_module(source, '__main__', file, load=False)
            run_main_object(getattr(mod, '__main', None))
        else:
            py_source = transpile(source)
            print(py_source, file=output or sys.stdout)
    except SemanticError as exc:
        exit('ERROR: %s' % exc)


def run_main_object(main):
    """
    Find and runs the "main" object of the module.
    """
    if main is None:
        click.secho('Warning:', fg='yellow', bold=True, nl=False)
        click.echo(' main function is not defined or is null')
    elif isinstance(main, (str, int, float, bool)):
        print(main)
    elif callable(main):
        print(main(*(input('%s: ' % x) for x in get_func_args(main))))
    else:
        print('result: %s' % main)


def get_func_args(func):
    sig = inspect.signature(func)
    return sig.parameters.values()
