"""cotizador: tablas nuevas (sprint 1)

Crea las 7 tablas del módulo Cotizador sin modificar ninguna tabla existente:
productos, fotos_producto, cotizaciones, versiones_cotizacion,
lineas_cotizacion, borradores_cotizacion y configuracion_cotizador.

Antes de aplicarla en producción: respaldo de MySQL (docs/actualizacion.md).

Revision ID: 7a3c91e5d2b4
Revises: daa06afda422
Create Date: 2026-12-18 15:00:00

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql


# revision identifiers, used by Alembic.
revision = '7a3c91e5d2b4'
down_revision = 'daa06afda422'
branch_labels = None
depends_on = None


def _imagen():
    return sa.LargeBinary().with_variant(mysql.MEDIUMBLOB(), "mysql")


def upgrade():
    op.create_table(
        'productos',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('codigo', sa.String(length=30), nullable=False),
        sa.Column('nombre', sa.String(length=150), nullable=False),
        sa.Column('sublineas', sa.Text(), nullable=True),
        sa.Column('medida', sa.String(length=60), nullable=True),
        sa.Column('marca', sa.String(length=60), nullable=True),
        sa.Column('modelo', sa.String(length=60), nullable=True),
        sa.Column('precio_referencia', sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column('orden_fijado', sa.Integer(), nullable=True),
        sa.Column('activo', sa.Boolean(), nullable=False),
        sa.Column('creado_en', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('codigo'),
    )
    op.create_table(
        'fotos_producto',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('producto_id', sa.Integer(), nullable=False),
        sa.Column('contenido', _imagen(), nullable=False),
        sa.Column('tipo_contenido', sa.String(length=40), nullable=False),
        sa.Column('creado_en', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['producto_id'], ['productos.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('producto_id'),
    )
    op.create_table(
        'configuracion_cotizador',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('lugar', sa.String(length=60), nullable=False),
        sa.Column('vigencia_dias_defecto', sa.Integer(), nullable=False),
        sa.Column('iva_defecto', sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column('terminos_frecuentes', sa.Text(), nullable=True),
        sa.Column('encabezado', _imagen(), nullable=True),
        sa.Column('pie', _imagen(), nullable=True),
        sa.Column('actualizado_en', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    # La FK hacia la versión vigente se agrega al final (referencia circular).
    op.create_table(
        'cotizaciones',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('numero', sa.String(length=20), nullable=False),
        sa.Column('cliente_id', sa.Integer(), nullable=False),
        sa.Column('version_vigente_id', sa.Integer(), nullable=True),
        sa.Column('estado', sa.Enum('emitida', 'aceptada', 'pagada', 'perdida'), nullable=False),
        sa.Column('codigo_enlace', sa.String(length=32), nullable=False),
        sa.Column('creado_en', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['cliente_id'], ['clientes.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('numero'),
        sa.UniqueConstraint('codigo_enlace'),
    )
    op.create_table(
        'versiones_cotizacion',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('cotizacion_id', sa.Integer(), nullable=False),
        sa.Column('numero_version', sa.Integer(), nullable=False),
        sa.Column('fecha', sa.Date(), nullable=False),
        sa.Column('att', sa.String(length=120), nullable=True),
        sa.Column('subtitulo', sa.String(length=150), nullable=True),
        sa.Column('nota', sa.Text(), nullable=True),
        sa.Column('terminos_pago', sa.Text(), nullable=True),
        sa.Column('foto_producto_id', sa.Integer(), nullable=True),
        sa.Column('descuento_tipo', sa.Enum('monto', 'porcentaje'), nullable=False),
        sa.Column('descuento_valor', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('iva_porcentaje', sa.Numeric(precision=5, scale=2), nullable=False),
        sa.Column('vigencia_dias', sa.Integer(), nullable=False),
        sa.Column('suma_lineas', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('descuento_monto', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('subtotal', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('iva_monto', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('total', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('son', sa.String(length=300), nullable=True),
        sa.Column('elaborada_por_id', sa.Integer(), nullable=False),
        sa.Column('creado_en', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['cotizacion_id'], ['cotizaciones.id']),
        sa.ForeignKeyConstraint(['elaborada_por_id'], ['usuarios.id']),
        sa.ForeignKeyConstraint(['foto_producto_id'], ['fotos_producto.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('cotizacion_id', 'numero_version', name='uq_version_por_cotizacion'),
    )
    op.create_table(
        'lineas_cotizacion',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('version_id', sa.Integer(), nullable=False),
        sa.Column('orden', sa.Integer(), nullable=False),
        sa.Column('producto_id', sa.Integer(), nullable=True),
        sa.Column('descripcion', sa.String(length=200), nullable=False),
        sa.Column('sublineas', sa.Text(), nullable=True),
        sa.Column('medida', sa.String(length=60), nullable=True),
        sa.Column('marca', sa.String(length=60), nullable=True),
        sa.Column('modelo', sa.String(length=60), nullable=True),
        sa.Column('cantidad', sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column('precio_unitario', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column('total', sa.Numeric(precision=12, scale=2), nullable=False),
        sa.ForeignKeyConstraint(['producto_id'], ['productos.id']),
        sa.ForeignKeyConstraint(['version_id'], ['versiones_cotizacion.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_table(
        'borradores_cotizacion',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('usuario_id', sa.Integer(), nullable=False),
        sa.Column('contenido', sa.Text(), nullable=False),
        sa.Column('cotizacion_id', sa.Integer(), nullable=True),
        sa.Column('creado_en', sa.DateTime(), nullable=True),
        sa.Column('actualizado_en', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['cotizacion_id'], ['cotizaciones.id']),
        sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('cotizaciones', schema=None) as batch_op:
        batch_op.create_foreign_key(
            'fk_cotizaciones_version_vigente', 'versiones_cotizacion',
            ['version_vigente_id'], ['id'],
        )


def downgrade():
    with op.batch_alter_table('cotizaciones', schema=None) as batch_op:
        batch_op.drop_constraint('fk_cotizaciones_version_vigente', type_='foreignkey')
    op.drop_table('borradores_cotizacion')
    op.drop_table('lineas_cotizacion')
    op.drop_table('versiones_cotizacion')
    op.drop_table('cotizaciones')
    op.drop_table('configuracion_cotizador')
    op.drop_table('fotos_producto')
    op.drop_table('productos')
