"""AWS Lambda の入口。"""

from mangum import Mangum

from .main import app

handler = Mangum(app, lifespan="off")
