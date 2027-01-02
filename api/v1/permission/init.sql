\getenv permission_password PERMISSION_PASSWORD
\getenv spice_password SPICE_PASSWORD

CREATE ROLE permission_app LOGIN PASSWORD :'permission_password';
CREATE ROLE spice_app LOGIN PASSWORD :'spice_password';
CREATE DATABASE permission_db OWNER permission_app;
CREATE DATABASE spice_db OWNER spice_app;
REVOKE CONNECT ON DATABASE permission_db FROM PUBLIC;
REVOKE CONNECT ON DATABASE spice_db FROM PUBLIC;
