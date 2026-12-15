ALTER TABLE accidents MODIFY COLUMN change_actor
  ENUM('anonymous_local_demo','anonymous_private_network','system','authenticated_editor') NULL;

ALTER TABLE locations MODIFY COLUMN change_actor
  ENUM('anonymous_local_demo','anonymous_private_network','system','authenticated_editor') NULL;
