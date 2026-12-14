"""Command-line tasks: ``flask add-user``."""
import click

from web.services.errors import ServiceError
from web.services.user_service import UserService


def init_app(app):

    @app.cli.command('add-user')
    @click.argument('name')
    @click.option('--email', help='Google account address, to sign in with Google.')
    @click.option('--username', help='Username, to sign in with a password.')
    @click.option('--password', help='Password for the username.')
    @click.option('--mentor', is_flag=True, help='Mentors can add and remove users.')
    def add_user(name, email, username, password, mentor):
        """Add a user called NAME. For the first user of a new database; after
        that a mentor adds people under Settings > Users."""
        try:
            user = UserService.create(name, email=email, username=username,
                                      password=password, is_mentor=mentor)
        except ServiceError as e:
            raise click.ClickException(e.message)
        click.echo(f'Added {user.name}')
