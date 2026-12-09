-- Product type is represented by categories; department/audience remains products.gender.
ALTER TABLE categories ADD CONSTRAINT uq_categories_name UNIQUE (name);

