import re
import os
import re
import sys

from glob import glob
from setuptools import setup, find_packages

SRC_FOLDER = '.'
PKG_NAME = 'spid_cie_oidc'

INSTALL_REQUIRES = [
    "Django>=5.2.17,<6.0",
    "cryptojwt>=1.11.0,<1.12",  # 1.9.x still imports SECT* curves removed in cryptography 46+
    "pydantic>=1.10.13,<2.0",
    "pytz>=2021.3",
    "aiohttp>=3.14.4,<4",
    "requests>=2.33.0,<3.0",
    "pydantic[email]",
    "djagger",
    # Security: pin transitive deps to fix known CVEs (pip-audit)
    "certifi>=2026.10.18",
    "cryptography>=49.0.0",
    "djangorestframework>=3.18.2",
    "dnspython>=2.9.0",
    "idna>=3.15",
    "sqlparse>=0.6.0",
    "urllib3>=2.8.0",
    "setuptools>=84.1.0",
]

with open(os.path.join(os.path.dirname(__file__), 'README.md'), encoding='utf-8') as readme:
    README = readme.read()

with open(f'{SRC_FOLDER}{os.path.sep}{PKG_NAME}/__init__.py', 'r') as fd:
    VERSION = re.search(
        r'^__version__\s*=\s*[\'"]([^\'"]*)[\'"]',
        fd.read(), re.MULTILINE
    ).group(1)

LICENSE = "License :: OSI Approved :: Apache Software License"

setup(
    name=PKG_NAME,
    version=VERSION,
    description="SPID/CIE OIDC Federation Entity",
    long_description=README,
    long_description_content_type='text/markdown',
    author='Giuseppe De Marco',
    author_email='demarcog83@gmail.com',
    license=LICENSE,
    url=f"https://github.com/peppelinux/{PKG_NAME.replace('_', '-')}",
    packages=[PKG_NAME, ],
    package_dir={f"{PKG_NAME}": f"{SRC_FOLDER}/{PKG_NAME}"},

    package_data={
        f"{PKG_NAME}": [
            i.replace(
                f'{SRC_FOLDER}{os.path.sep}{PKG_NAME}{os.path.sep}', ''
            )
            for i in glob(
                f'{SRC_FOLDER}{os.path.sep}{PKG_NAME}{os.path.sep}**',
                recursive=True
            )
            if i and '__pycache__' not in i
        ]
    },
    classifiers=[
        "Development Status :: 5 - Production/Stable",
        LICENSE,
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Programming Language :: Python :: 3.13",
        "Topic :: Software Development :: Libraries :: Python Modules"],
    python_requires=">=3.11",
    install_requires=INSTALL_REQUIRES,
    zip_safe=False,
)
